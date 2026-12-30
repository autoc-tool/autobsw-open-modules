mod common;

use serde_json::{json, Value};
use std::{
    fs,
    path::{Path, PathBuf},
};
use tempfile::{tempdir, TempDir};

fn run(dir: &Path, args: &[&str], expected: i32) -> Value {
    let result = common::command(dir).args(args).output().unwrap();
    let out = String::from_utf8(result.stdout).unwrap();
    assert_eq!(
        result.status.code(),
        Some(expected),
        "{out} {}",
        String::from_utf8_lossy(&result.stderr)
    );
    serde_json::from_str(&out).unwrap()
}
fn root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
}
fn sample(board: &str) -> TempDir {
    sample_from(&format!("verified-{board}"))
}
fn sample_from(example: &str) -> TempDir {
    let d = tempdir().unwrap();
    let path = root().join(format!("examples/{example}/AutoBsw.abp"));
    run(
        d.path(),
        &["init", "--template", path.to_str().unwrap(), "--out", "p"],
        0,
    );
    d
}
fn change(d: &Path, file: &str, edit: impl FnOnce(&mut Value)) {
    let file = d.join("p/config").join(file);
    let mut data: Value = serde_json::from_slice(&fs::read(&file).unwrap()).unwrap();
    edit(&mut data);
    fs::write(file, serde_json::to_vec(&data).unwrap()).unwrap()
}
fn verify(d: &Path, variant: &str, code: i32) -> Value {
    run(
        d,
        &[
            "verify",
            "--details",
            "--project",
            "p/AutoBsw.abp",
            "--variant",
            variant,
        ],
        code,
    )
}
fn has(result: &Value, name: &str) {
    assert!(
        result["diagnostics"]
            .as_array()
            .unwrap()
            .iter()
            .any(|v| v["ruleId"] == name),
        "{result}"
    );
}

fn generated(d: &Path) -> PathBuf {
    let r = run(
        d,
        &[
            "generate",
            "--project",
            "p/AutoBsw.abp",
            "--variant",
            "A",
            "--out",
            "out",
        ],
        0,
    );
    d.join(r["manifest"].as_str().unwrap())
        .parent()
        .unwrap()
        .to_owned()
}

#[test]
fn build_is_optional_and_modules_own_their_sources() {
    let tmp = sample_from("build-scm7");
    let d = tmp.path();
    let v = verify(d, "A", 0);
    assert!(v["targets"]["A"].get("derived").is_none());
    assert!(!d.join("out").exists());
    let gen = generated(d);
    for path in [
        "generated/build/CMakeLists.txt",
        "generated/build/CMakePresets.json",
        "generated/build/toolchain.cmake",
        "runtime/os/src/nuttx/CMakeLists.txt",
        "runtime/os/src/rt_framework/CMakeLists.txt",
        "runtime/os/src/port/CMakeLists.txt",
        "runtime/can/src/CMakeLists.txt",
    ] {
        assert!(gen.join(path).is_file(), "{path}");
    }
    let os = fs::read_to_string(gen.join("runtime/os/src/CMakeLists.txt")).unwrap();
    assert!(os.contains("add_subdirectory(nuttx)") && !os.contains("Can"));
    let top = fs::read_to_string(gen.join("generated/build/CMakeLists.txt")).unwrap();
    assert!(top.contains("add_subdirectory") && !top.contains("Can.c") && !top.contains("nuttx"));
    change(d, "../AutoBsw.abp", |p| {
        p["modules"].as_object_mut().unwrap().remove("Build");
    });
    let bare = generated(d);
    assert!(!bare.join("generated/build").exists());
    assert!(bare.join("generated/Can_Cfg.h").exists());
}

#[test]
fn static_build_and_invalid_profile_combinations() {
    let tmp = sample_from("build-mcm7");
    let d = tmp.path();
    change(d, "Build.abc", |p| {
        p["Profile"]["Output"]["value"] = json!("Static");
        p["Profile"]["Optimization"]["value"] = json!("O3");
        p["Profile"]["Compiler"]["value"] = json!("unexpected");
    });
    let r = verify(d, "A", 2);
    for id in [
        "BUILD_STATIC_INPUTS",
        "BUILD_OPTIMIZATION",
        "BUILD_COMPILER",
    ] {
        has(&r, id);
    }
    change(d, "Build.abc", |p| {
        for (key, value) in [
            ("Optimization", "Os"),
            ("Compiler", "GCC"),
            ("Application", "None"),
            ("LinkerScript", "None"),
        ] {
            p["Profile"][key]["value"] = json!(value);
        }
    });
    let gen = generated(d);
    let top = fs::read_to_string(gen.join("generated/build/CMakeLists.txt")).unwrap();
    assert!(top.contains("add_library(autobsw STATIC)") && top.contains("-Os "));
    assert!(!top.contains("add_executable") && !top.contains("demo.c"));
}

#[test]
fn can_filter_pairs_are_checked_per_variant_with_build() {
    let tmp = sample("scm7");
    let d = tmp.path();
    verify(d, "A", 0);
    change(d, "Can.abc", |p| {
        p["Controller"][0]["CanHwFilterCode"] = json!({
            "&url":"/AutoBsw/Can/Can0/CanHwFilterCode",
            "&leafKind":"var",
            "$attr":{},
            "value":0
        });
    });
    has(&verify(d, "A", 2), "CAN_PAIR");
    verify(d, "B", 0);
}

#[test]
fn both_boards_and_all_four_can_mode_combinations() {
    for (board, a, b) in [("scm7", [1, 0], [1, 1]), ("mcm7", [0, 1], [0, 0])] {
        let tmp = sample(board);
        let d = tmp.path();
        for (variant, modes) in [("A", a), ("B", b)] {
            let v = verify(d, variant, 0);
            assert!(v.get("manifest").is_none() && v.get("manifestSha256").is_none());
            let r = run(
                d,
                &[
                    "generate",
                    "--project",
                    "p/AutoBsw.abp",
                    "--variant",
                    variant,
                    "--out",
                    "out",
                ],
                0,
            );
            let ctx = &r["targets"][variant];
            assert_eq!(v["targets"][variant]["effective"], ctx["effective"]);
            assert_eq!(
                ctx["derived"]["Os"]["cores"],
                if board == "scm7" { 1 } else { 4 }
            );
            for (id, mode) in modes.iter().enumerate() {
                let c = &ctx["derived"]["Can"]["controllers"][id];
                assert_eq!(c["id"], id);
                assert_eq!(c["polling"], *mode);
            }
            let m = d.join(r["manifest"].as_str().unwrap());
            let entry =
                fs::read_to_string(m.parent().unwrap().join("generated/Os_Entry.c")).unwrap();
            assert_eq!(entry.contains("Can_MainFunction_Read"), modes.contains(&1));
            assert!(entry.contains("GetCoreID() == 0u"));
        }
    }
}
#[test]
fn invalid_stack_mask_and_callback_block_generation() {
    let tmp = sample("scm7");
    let d = tmp.path();
    change(d, "Os.abc", |x| {
        let t = &mut x["Task"];
        t["StackBytes"]["value"] = json!(2044);
        t["Callback"]["value"] = json!(format!("App_{}", "A".repeat(60)));
        t["EventMask"]["value"] = json!(3);
    });
    let result = verify(d, "A", 2);
    for id in ["OS_STACK_RANGE", "OS_CALLBACK", "OS_EVENT"] {
        has(&result, id);
    }
    run(
        d,
        &[
            "generate",
            "--project",
            "p/AutoBsw.abp",
            "--variant",
            "A",
            "--out",
            "bad",
        ],
        2,
    );
    assert!(!d.join("bad").exists());
}
#[test]
fn invalid_can_handles_map_to_original_variant_rows() {
    let tmp = sample("scm7");
    let d = tmp.path();
    change(d, "Can.abc", |x| {
        x["Controller"][3]["Hth"]["value"] = json!(1);
        x["Controller"][3]["Hrh"]["value"] = json!(0);
    });
    verify(d, "A", 0);
    let bad = verify(d, "B", 2);
    for key in ["Hth", "Hrh"] {
        assert!(bad["diagnostics"]
            .as_array()
            .unwrap()
            .iter()
            .any(|v| v["ruleId"] == "CAN_HANDLE_DUPLICATE"
                && v["pointer"] == format!("/Controller/3/{key}")
                && v["related"][0] == format!("/Controller/1/{key}")));
    }
}
#[test]
fn duplicate_controller_ids_are_rejected_within_each_variant() {
    let tmp = sample("scm7");
    let d = tmp.path();
    change(d, "Can.abc", |x| {
        x["Controller"][0]["Id"]["value"] = json!(1);
    });
    has(&verify(d, "A", 2), "CAN_ID");
    verify(d, "B", 0);
    change(d, "Can.abc", |x| {
        x["Controller"][0]["Id"]["value"] = json!(0);
        x["Controller"][1]["Id"]["value"] = json!(1);
    });
    verify(d, "A", 0);
    has(&verify(d, "B", 2), "CAN_ID");
}
#[test]
fn runner_failure_cannot_be_reported_as_success() {
    let tmp = sample("scm7");
    let d = tmp.path();
    let args = [
        "check-target",
        "--project",
        "p/AutoBsw.abp",
        "--variant",
        "A",
        "--out",
        "test",
        "--run",
        "absent.ps1",
    ];
    let result = run(d, &args, 2);
    assert_eq!(result["runtimeVerified"], false);
    has(&result, "TARGET_RUN");
    run(
        d,
        &[
            "verify",
            "--format",
            "json",
            "--project",
            "p/AutoBsw.abp",
            "--all",
            "--run",
            "absent.ps1",
            "--out",
            "test",
        ],
        3,
    );
}
