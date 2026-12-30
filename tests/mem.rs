mod common;

use serde_json::{json, Value};
use std::{fs, path::Path};

fn cli(d: &Path, args: &[&str], code: i32) -> Value {
    let result = common::command(d).args(args).output().unwrap();
    let report: Value = serde_json::from_slice(&result.stdout).unwrap();
    assert_eq!(result.status.code(), Some(code), "{report}");
    report
}
fn prepare(board: &str) -> tempfile::TempDir {
    let tmp = tempfile::tempdir().unwrap();
    let p = Path::new(env!("CARGO_MANIFEST_DIR")).join(format!("examples/mem-{board}/AutoBsw.abp"));
    cli(
        tmp.path(),
        &["init", "--template", p.to_str().unwrap(), "--out", "p"],
        0,
    );
    tmp
}
fn change(d: &Path, edit: impl FnOnce(&mut Value)) {
    let f = d.join("p/config/Mem_External.abc");
    let mut data: Value = serde_json::from_slice(&fs::read(&f).unwrap()).unwrap();
    edit(&mut data["MemInstance"][0]);
    fs::write(f, serde_json::to_vec(&data).unwrap()).unwrap();
}
fn verify(d: &Path, code: i32) -> Value {
    cli(
        d,
        &[
            "verify",
            "--project",
            "p/AutoBsw.abp",
            "--all",
            "--format",
            "json",
        ],
        code,
    )
}
fn generate(d: &Path, code: i32) -> Value {
    cli(
        d,
        &[
            "generate",
            "--project",
            "p/AutoBsw.abp",
            "--variant",
            "Demo",
            "--out",
            "out",
        ],
        code,
    )
}
fn has(r: &Value, id: &str) {
    assert!(
        r["diagnostics"]
            .as_array()
            .unwrap()
            .iter()
            .any(|v| v["ruleId"] == id),
        "{r}"
    );
}
#[test]
fn memory_windows_geometry_and_timing_are_enforced() {
    let tmp = prepare("scm7");
    let d = tmp.path();
    change(d, |x| {
        // Includes the last four KiB of the internal controller registers.
        x["BaseAddress"]["value"] = json!(0x10041000);
        x["PageSize"]["value"] = json!(24);
        x["TimeoutUs"]["value"] = json!(16000);
        x["Persistence"]["value"] = json!("unsafe");
        x["MemSectorBatch"][0]["MemNumberOfSectors"]["value"] = json!(2);
    });
    let r = verify(d, 2);
    let file = d.join("p/config/Mem_Internal.abc");
    let mut internal: Value = serde_json::from_slice(&fs::read(&file).unwrap()).unwrap();
    internal["MemInstance"][0]["PageSize"]["value"] = json!(24);
    fs::write(file, serde_json::to_vec(&internal).unwrap()).unwrap();
    let text = common::command(d)
        .args(["verify", "--project", "p/AutoBsw.abp", "--all"])
        .output()
        .unwrap();
    assert_eq!(text.status.code(), Some(2));
    let report = String::from_utf8(text.stdout).unwrap();
    assert!(
        report.contains("[Demo] /Mem_External/MemInstance/0")
            && report.contains("[Demo] /Mem_Internal/MemInstance/0"),
        "{report}"
    );
    assert!(!report.contains(".abc"));
    for id in [
        "MEM_OVERLAP",
        "MEM_GEOMETRY",
        "MEM_TIMEOUT",
        "MEM_PERSISTENCE",
        "MEM_CAPACITY",
    ] {
        has(&r, id);
    }
    has(&generate(d, 2), "MEM_OVERLAP");
    assert!(!d.join("out").exists());
}
#[test]
fn memory_instances_share_code_but_not_addresses() {
    let tmp = prepare("mcm7");
    let d = tmp.path();
    let v = verify(d, 0);
    assert_eq!(v, json!({"ok":true}));
    let r = generate(d, 0);
    let root = d.join(r["manifest"].as_str().unwrap());
    let m: Value = serde_json::from_slice(&fs::read(&root).unwrap()).unwrap();
    assert_eq!(
        m["sources"]
            .as_array()
            .unwrap()
            .iter()
            .filter(|x| x.as_str().unwrap().ends_with("/Mem.c"))
            .count(),
        1
    );
    let gen = root.parent().unwrap().join("generated");
    for (name, base) in [("Mem_Internal", 268435456), ("Mem_External", 285212672)] {
        let repl = fs::read_to_string(gen.join(format!("mem/{name}.repl"))).unwrap();
        assert!(
            repl.contains(&format!("flash_{name}_0:"))
                && repl.contains(&format!("@ sysbus {base}"))
        );
    }
    let header = fs::read_to_string(gen.join("Mem_External_Cfg.h")).unwrap();
    assert!(header.contains("Mem_External_DEVICE_0_BATCH_1_OFFSET 4096u"));
    let route = &r["targets"]["Demo"]["derived"]["MemAcc"]["routes"][1];
    assert_eq!(route["batch"], 1);
    assert_eq!(route["driver"], "Mem_External");
}
#[test]
fn isolated_address_space_and_image_modes() {
    let tmp = prepare("scm7");
    let d = tmp.path();
    for mode in ["ReadOnly", "Volatile", "Persistent", "Snapshot"] {
        change(d, |x| x["Persistence"]["value"] = json!(mode));
        verify(d, 0);
    }
    change(d, |x| x["BaseAddress"]["value"] = json!(0x17fff000));
    has(&verify(d, 2), "MEM_WINDOW");
    change(d, |x| x["BaseAddress"]["value"] = json!(0x10042000));
    verify(d, 0);
}
