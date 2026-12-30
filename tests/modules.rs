mod common;

use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{fs, path::Path};
use tempfile::{tempdir, TempDir};

fn write(path: &Path, data: &Value) {
    fs::write(path, serde_json::to_vec(data).unwrap()).unwrap()
}
fn amend(path: &Path, f: impl FnOnce(&mut Value)) {
    let mut v = serde_json::from_slice(&fs::read(path).unwrap()).unwrap();
    f(&mut v);
    write(path, &v)
}
fn run(root: &Path, code: i32) -> Value {
    let out = common::command(root)
        .args([
            "generate",
            "--project",
            "AutoBsw.abp",
            "--variant",
            "V",
            "--out",
            "out",
            "--modules",
            "packages",
        ])
        .output()
        .unwrap();
    assert_eq!(out.status.code(), Some(code), "{out:?}");
    serde_json::from_slice(&out.stdout).unwrap()
}
fn asset(p: &Path, name: &str, body: &[u8]) -> String {
    fs::write(p.join(name), body).unwrap();
    format!("{:x}", Sha256::digest(body))
}
fn fixture(names: &[&str]) -> TempDir {
    let d = tempdir().unwrap();
    let root = d.path();
    let mut modules = json!({});
    for name in names {
        let dir = root
            .join("packages")
            .join(format!("{}_3.2.1", name.to_ascii_uppercase()));
        fs::create_dir_all(&dir).unwrap();
        let xml = format!(
            r#"<AUTOSAR xmlns="http://autosar.org/schema/r4.0"><AR-PACKAGE><SHORT-NAME>Vendor</SHORT-NAME>
 <ECUC-MODULE-DEF><SHORT-NAME>{name}</SHORT-NAME><LOWER-MULTIPLICITY>1</LOWER-MULTIPLICITY><UPPER-MULTIPLICITY>1</UPPER-MULTIPLICITY>
 </ECUC-MODULE-DEF></AR-PACKAGE></AUTOSAR>"#
        );
        let config = format!("{name}.abc");
        let url = format!("/Vendor/{name}");
        modules[name] = json!({"version":"3.2.1","config":config,"root":url});
        write(&root.join(config), &json!({"&url":url}));
        let meta = json!({"apiVersion":1,"version":"3.2.1","name":name,"definition":"module.arxml","platforms":["virtual"],
 "templates":{"output.j2":format!("generated/{name}.h")},"files":{"module.arxml":asset(&dir,"module.arxml",xml.as_bytes()),"output.j2":asset(&dir,"output.j2",b"/* {{ variant }} */")}});
        write(&dir.join("module.json"), &meta);
    }
    write(
        &root.join("AutoBsw.abp"),
        &json!({"formatVersion":2,"modules":modules,"variants":{"V":{}},"platform":"virtual"}),
    );
    d
}
fn failure(root: &Path, expected: &str) {
    let result = run(root, 3);
    assert!(result.to_string().contains(expected), "{result}");
    assert!(!root.join("out").exists())
}
#[test]
#[cfg_attr(not(feature = "licensed"), ignore = "Requires a test module license")]
fn third_party_only_and_pinned() {
    let d = fixture(&["Blink"]);
    let root = d.path();
    let m = run(root, 0);
    let manifest = root.join(m["manifest"].as_str().unwrap());
    assert_eq!(
        fs::read_to_string(manifest.parent().unwrap().join("generated/Blink.h")).unwrap(),
        "/* V */"
    );
    amend(&root.join("AutoBsw.abp"), |doc| {
        doc["modules"]["Blink"]["sha256"] = json!("wrong")
    });
    assert!(run(root, 3).to_string().contains("lock mismatch"));
}
#[test]
#[cfg_attr(not(feature = "licensed"), ignore = "Requires a test module license")]
fn reject_wrong_api_platform_and_unknown_dependency() {
    let d = fixture(&["Blink"]);
    let root = d.path();
    let m = root.join("packages/BLINK_3.2.1/module.json");
    amend(&m, |v| v["apiVersion"] = json!(2));
    failure(root, "API mismatch");
    amend(&m, |v| v["apiVersion"] = json!(1));
    amend(&root.join("AutoBsw.abp"), |v| {
        v["platform"] = json!("other")
    });
    failure(root, "unsupported platform other for Blink");
    amend(&root.join("AutoBsw.abp"), |v| {
        v.as_object_mut().unwrap().remove("platform");
    });
    failure(root, "missing platform required by Blink");
    amend(&root.join("AutoBsw.abp"), |v| {
        v["platform"] = json!("virtual")
    });
    amend(&m, |v| v["dependencies"] = json!(["Power"]));
    failure(root, "requires Power")
}
#[test]
#[cfg_attr(not(feature = "licensed"), ignore = "Requires a test module license")]
fn cycle_and_collision() {
    let d = fixture(&["Light", "Power"]);
    let root = d.path();
    let l = root.join("packages/LIGHT_3.2.1/module.json");
    let p = root.join("packages/POWER_3.2.1/module.json");
    amend(&l, |v| v["dependencies"] = json!(["Power"]));
    amend(&p, |v| v["dependencies"] = json!(["Light"]));
    failure(root, "cycle");
    amend(&p, |v| {
        v["dependencies"] = json!([]);
        v["templates"]["output.j2"] = json!("generated/light.h")
    });
    failure(root, "output collision");
}
#[test]
#[cfg_attr(not(feature = "licensed"), ignore = "Requires a test module license")]
fn corrupt_asset_and_path_escape() {
    let d = fixture(&["Blink"]);
    let root = d.path();
    let p = root.join("packages/BLINK_3.2.1");
    amend(&p.join("module.json"), |v| {
        v["templates"]["output.j2"] = json!("generated/../../escape.h")
    });
    failure(root, "unsafe module path");
    assert!(!root.join("escape.h").exists());
    fs::write(p.join("output.j2"), "tampered").unwrap();
    failure(root, "hash mismatch")
}
#[test]
#[cfg_attr(not(feature = "licensed"), ignore = "Requires a test module license")]
fn unsupported_plugin_manifest_is_rejected() {
    let d = fixture(&["Blink"]);
    let root = d.path();
    amend(&root.join("packages/BLINK_3.2.1/module.json"), |v| {
        v["plugin"] = json!("legacy.wasm");
    });
    failure(root, "unknown field `plugin`");
}
fn install_can(root: &Path, version: &str) -> String {
    let folder = format!("CAN_{version}");
    let dest = root.join("packages").join(&folder);
    fs::create_dir_all(&dest).unwrap();
    let source = root.join("packages/CAN_3.2.1");
    let mut spec: Value =
        serde_json::from_slice(&fs::read(source.join("module.json")).unwrap()).unwrap();
    spec["version"] = json!(version);
    spec.as_object_mut().unwrap().remove("platforms");
    fs::copy(source.join("module.arxml"), dest.join("module.arxml")).unwrap();
    spec["files"]["output.j2"] = json!(asset(&dest, "output.j2", folder.as_bytes()));
    write(&dest.join("module.json"), &spec);
    folder
}

#[test]
#[cfg_attr(not(feature = "licensed"), ignore = "Requires a test module license")]
fn exact_version_is_independent_of_the_project_platform() {
    let d = fixture(&["Can"]);
    let root = d.path();
    let id = install_can(root, "2.0.0");
    install_can(root, "1.0.0");
    assert!(root
        .join("packages")
        .join(&id)
        .join("module.json")
        .is_file());
    for (board, version, expected) in [
        (Some("scm7"), "2.0.0", "CAN_2.0.0"),
        (Some("SCM7"), "1.0.0", "CAN_1.0.0"),
        (Some("mcm7"), "2.0.0", "CAN_2.0.0"),
        (None, "2.0.0", "CAN_2.0.0"),
    ] {
        amend(&root.join("AutoBsw.abp"), |v| {
            if let Some(target) = board {
                v["platform"] = json!(target);
            } else {
                v.as_object_mut().unwrap().remove("platform");
            }
            v["modules"]["Can"]["version"] = json!(version)
        });
        let r = run(root, 0);
        let file = root.join(r["manifest"].as_str().unwrap());
        assert_eq!(
            fs::read_to_string(file.parent().unwrap().join("generated/Can.h")).unwrap(),
            expected
        )
    }
}
#[test]
#[cfg_attr(not(feature = "licensed"), ignore = "Requires a test module license")]
fn wrong_version_is_never_substituted() {
    let d = fixture(&["Can"]);
    let root = d.path();
    install_can(root, "1.0.0");
    amend(&root.join("AutoBsw.abp"), |v| {
        v["platform"] = json!("scm7");
        v["modules"]["Can"]["version"] = json!("2.0.0")
    });
    failure(root, "no module for Can at version 2.0.0");
}
#[test]
#[cfg_attr(not(feature = "licensed"), ignore = "Requires a test module license")]
fn platform_named_folder_is_not_a_fallback() {
    let d = fixture(&["Can"]);
    let root = d.path();
    fs::rename(
        root.join("packages/CAN_3.2.1"),
        root.join("packages/CAN_VIRTUAL_3.2.1"),
    )
    .unwrap();
    failure(root, "no module for Can at version 3.2.1");
}
#[test]
#[cfg_attr(not(feature = "licensed"), ignore = "Requires a test module license")]
fn mismatched_flat_directory_is_rejected() {
    let d = fixture(&["Blink"]);
    amend(&d.path().join("packages/BLINK_3.2.1/module.json"), |v| {
        v["name"] = json!("Other")
    });
    failure(d.path(), "identity mismatch")
}

#[test]
#[cfg_attr(not(feature = "licensed"), ignore = "Requires a test module license")]
fn dependencies_accept_different_versions_of_the_same_driver_type() {
    let d = fixture(&["Mem", "Access"]);
    let root = d.path();
    let pkg = root.join("packages/MEM_3.2.1");
    let def = fs::read_to_string(pkg.join("module.arxml")).unwrap();
    let xml = def.replace("<UPPER-MULTIPLICITY>1", "<UPPER-MULTIPLICITY>3");
    let vendor = root.join("packages/MEM_QSPI_3.3.0");
    fs::create_dir_all(&vendor).unwrap();
    fs::create_dir_all(pkg.join("runtime")).unwrap();
    let spec = pkg.join("module.json");
    amend(&spec, |m| {
        m["files"]["module.arxml"] = json!(asset(&pkg, "module.arxml", xml.as_bytes()));
        m["files"]["runtime/common.c"] = json!(asset(&pkg, "runtime/common.c", b"int shared;"));
    });
    for id in ["MemB", "MemC"] {
        write(
            &root.join(format!("{id}.abc")),
            &json!({"&url":format!("/Vendor/{id}")}),
        );
    }
    let project = root.join("AutoBsw.abp");
    amend(&project, |v| {
        for id in ["MemB", "MemC"] {
            v["modules"][id] = json!({"package":"Mem","version":"3.2.1","root":format!("/Vendor/{id}"),"config":format!("{id}.abc")});
        }
    });
    failure(root, "output collision");
    amend(&spec, |m| {
        m["templates"]["output.j2"] = json!("generated/{instance}.h")
    });
    let meta = json!({"name":"Mem_Qspi","moduleType":"Mem","version":"3.3.0","apiVersion":1,"definition":"module.arxml",
        "templates":{"q.j2":"generated/{instance}.h"},"files":{"module.arxml":asset(&vendor,"module.arxml",xml.as_bytes()),"q.j2":asset(&vendor,"q.j2",b"/* QSPI {{ instance }} */")}});
    write(&vendor.join("module.json"), &meta);
    amend(&project, |v| {
        v["modules"]["MemC"]["package"] = json!("Mem_Qspi");
        v["modules"]["MemC"]["version"] = json!("3.3.0")
    });
    let access = root.join("packages/ACCESS_3.2.1/module.json");
    amend(&access, |m| m["dependencies"] = json!(["Mem"]));
    let r = run(root, 0);
    let path = root.join(r["manifest"].as_str().unwrap());
    let manifest: Value = serde_json::from_slice(&fs::read(&path).unwrap()).unwrap();
    assert_eq!(manifest["sources"], json!(["runtime/common.c"]));
    assert_eq!(manifest["instances"]["MemC"]["package"], "Mem_Qspi");
    assert_eq!(
        manifest["packages"]["Access"]["dependencies"],
        json!(["Mem"])
    );
    assert_eq!(manifest["modules"]["Mem"], "3.2.1");
    assert_eq!(manifest["modules"]["MemC"], "3.3.0");
    assert_eq!(
        fs::read_to_string(path.parent().unwrap().join("generated/MemC.h")).unwrap(),
        "/* QSPI MemC */"
    );
}

#[test]
#[cfg_attr(not(feature = "licensed"), ignore = "Requires a test module license")]
fn singleton_multiplicity_and_instance_roots_are_checked() {
    let d = fixture(&["Blink"]);
    let root = d.path();
    let proj = root.join("AutoBsw.abp");
    write(&root.join("Other.abc"), &json!({"&url":"/Vendor/Other"}));
    amend(
        &proj,
        |v| v["modules"]["Other"] = json!({"package":"Blink","version":"3.2.1","config":"Other.abc","root":"/Vendor/Blink"}),
    );
    failure(root, "invalid instance root");
    amend(&proj, |v| {
        v["modules"]["Other"]["root"] = json!("/Vendor/Other")
    });
    failure(root, "module multiplicity");
}
