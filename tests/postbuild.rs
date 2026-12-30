mod common;

use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    fs,
    path::{Path, PathBuf},
};
use tempfile::TempDir;

struct Demo(TempDir);
fn read(path: impl AsRef<Path>) -> Value {
    serde_json::from_slice(&fs::read(path).unwrap()).unwrap()
}
impl Demo {
    fn run(&self, args: &[&str], exit: i32) -> Value {
        let r = common::command(self.0.path()).args(args).output().unwrap();
        let v: Value = serde_json::from_slice(&r.stdout).unwrap();
        assert_eq!(r.status.code(), Some(exit), "{v}");
        v
    }
    fn new(mode: &str) -> Self {
        let case = Self(tempfile::tempdir().unwrap());
        let template = format!(
            "{}/examples/can-{mode}/AutoBsw.abp",
            env!("CARGO_MANIFEST_DIR")
        );
        case.run(&["init", "--template", &template, "--out", "ecu"], 0);
        case
    }
    fn edit(&self, path: &str, f: impl FnOnce(&mut Value)) {
        let path = self.0.path().join("ecu").join(path);
        let mut doc = read(&path);
        f(&mut doc);
        fs::write(path, serde_json::to_vec(&doc).unwrap()).unwrap();
    }
    fn generate(&self) -> PathBuf {
        let r = self.run(
            &["generate", "--project", "ecu/AutoBsw.abp", "--out", "out"],
            0,
        );
        self.0
            .path()
            .join(r["manifest"].as_str().unwrap())
            .parent()
            .unwrap()
            .to_owned()
    }
    fn verify(&self, exit: i32) -> Value {
        self.run(
            &[
                "verify",
                "--project",
                "ecu/AutoBsw.abp",
                "--variant",
                "A",
                "--details",
            ],
            exit,
        )
    }

    fn run_local(&self, op: &str, exit: i32) -> Value {
        let mut args = vec![
            op,
            "--modules",
            "modules",
            "--project",
            "ecu/AutoBsw.abp",
            "--format",
            "json",
        ];
        if op == "generate" {
            args.extend(["--out", "out"]);
        }
        self.run(&args, exit)
    }

    fn copy_can(&self) -> PathBuf {
        self.edit("AutoBsw.abp", |v| {
            v["modules"]
                .as_object_mut()
                .unwrap()
                .retain(|k, _| k == "Can")
        });
        let project = read(self.0.path().join("ecu/AutoBsw.abp"));
        let folder = format!(
            "CAN_{}",
            project["modules"]["Can"]["version"].as_str().unwrap()
        );
        let source = common::modules_dir().join(&folder);
        let local = self.0.path().join("modules").join(&folder);
        let spec = read(source.join("module.json"));
        for file in spec["files"]
            .as_object()
            .unwrap()
            .keys()
            .map(String::as_str)
            .chain(["module.json", "module.sig"])
            .chain(spec["rules"].as_str())
            .chain(
                spec["scripts"]
                    .as_array()
                    .into_iter()
                    .flatten()
                    .map(|s| s.as_str().unwrap()),
            )
        {
            let dest = local.join(file);
            fs::create_dir_all(dest.parent().unwrap()).unwrap();
            fs::copy(source.join(file), dest).unwrap();
        }
        local
    }
}

#[test]
fn signed_can_checks_all_inputs_even_during_verify() {
    let case = Demo::new("selectable");
    let project = read(case.0.path().join("ecu/AutoBsw.abp"));
    let os = format!(
        "OS_{}",
        project["modules"]["Os"]["version"].as_str().unwrap()
    );
    let local = case.copy_can();
    case.run_local("verify", 0);
    let reject = || {
        for op in ["verify", "generate"] {
            let report = case.run_local(op, 3);
            assert_eq!(report["ok"], false, "{report}");
        }
        assert!(!case.0.path().join("out").exists());
    };
    let signature = local.join("module.sig");
    let original = fs::read(&signature).unwrap();
    for invalid in [
        Vec::new(),
        b"invalid".to_vec(),
        fs::read(common::modules_dir().join(os).join("module.sig")).unwrap(),
    ] {
        fs::write(&signature, invalid).unwrap();
        reject();
    }
    fs::write(&signature, original).unwrap();
    for file in [
        "module.json",
        "Can.arxml",
        "rules.json",
        "validation/routing.rhai",
        "templates/derive.json.j2",
        "templates/Can_Cfg.h.j2",
        "src/Can.c",
        "include/Can.h",
    ] {
        let path = local.join(file);
        let bytes = fs::read(&path).unwrap();
        fs::write(&path, [bytes.as_slice(), b"\n"].concat()).unwrap();
        reject();
        fs::write(&path, bytes).unwrap();
    }
    case.run_local("verify", 0);
    fs::remove_file(signature).unwrap();
    if cfg!(feature = "licensed") {
        case.run_local("verify", 0);
    } else {
        let report = case.run_local("verify", 4);
        assert_eq!(report["diagnostics"][0]["ruleId"], "AUTH");
    }
}

#[test]
#[cfg_attr(not(feature = "licensed"), ignore = "Requires a modified Can package")]
fn reject_templates_that_leak_post_build_data_into_shared_headers() {
    let case = Demo::new("selectable");
    let local = case.copy_can();
    // Deliberately customize only this test's private package.
    fs::remove_file(local.join("module.sig")).unwrap();
    let mut spec = read(local.join("module.json"));
    let header = "templates/Can_Cfg.h.j2";
    let bad = "#define LEAK {{ controllers[0].rate }}";
    fs::write(local.join(header), bad).unwrap();
    spec["files"][header] = json!(format!("{:x}", Sha256::digest(bad.as_bytes())));
    fs::write(
        local.join("module.json"),
        serde_json::to_vec(&spec).unwrap(),
    )
    .unwrap();
    case.run_local("verify", 0);
    let error = case.run_local("generate", 2);
    assert_eq!(
        error["diagnostics"][0]["ruleId"], "CONFIG_OUTPUT",
        "{error}"
    );
    assert!(!case.0.path().join("out").exists());
}
#[test]
fn independent_loadable_and_static_configuration_never_merge_implicitly() {
    for mode in [
        "postBuildLoadable",
        "postBuildSelectable",
        "linkTime",
        "preCompile",
    ] {
        let case = Demo::new("separate");
        case.edit("AutoBsw.abp", |v| {
            v["modules"]["Can"]["configurationVariant"] = json!(mode)
        });
        let r = case.run(
            &[
                "generate",
                "--project",
                "ecu/AutoBsw.abp",
                "--all",
                "--out",
                "out",
            ],
            0,
        );
        assert_eq!(r["firmwareGroups"], json!([["A"], ["B"]]));
        assert!(r.get("manifest").is_none());
        for key in ["A", "B"] {
            let m = read(case.0.path().join(r["manifests"][key].as_str().unwrap()));
            assert_eq!(m["firmwareVariants"], json!([key]));
            assert_eq!(
                m["configurationSets"].as_array().map(Vec::len),
                mode.starts_with("post").then_some(1)
            );
            assert_eq!(
                m["effective"]["Can"]["Controller"][0]["CanControllerBaudRate"],
                if key == "A" { 500 } else { 250 }
            );
        }
    }
}
#[test]
fn unbound_single_image_has_no_variant_suffix() {
    let case = Demo::new("single");
    let p = case.generate();
    let m = read(p.join("manifest.json"));
    assert!(m.get("firmwareVariants").is_none());
    assert!(p.join("generated/Can_PBcfg.bin").exists());
    assert!(!p.join("generated/Can_PBcfg_default.bin").exists());
    assert!(!fs::read_to_string(p.join("generated/EcuM_Can.c"))
        .unwrap()
        .contains("return *(const volatile"));
}
#[test]
fn ordered_partial_firmware_and_validation_closure() {
    let case = Demo::new("grouped");
    case.edit("AutoBsw.abp", |v| v["firmwareGroups"] = json!([["B", "A"]]));
    let r = case.run(
        &[
            "generate",
            "--project",
            "ecu/AutoBsw.abp",
            "--out",
            "out",
            "--all",
        ],
        0,
    );
    assert_eq!(r["firmwareGroups"], json!([["B", "A"], ["C"], ["D"]]));
    assert_eq!(r["manifests"].as_object().unwrap().len(), 3);
    let select = |v: &str| {
        case.run(
            &[
                "generate",
                "--project",
                "ecu/AutoBsw.abp",
                "--variant",
                v,
                "--out",
                "out",
            ],
            0,
        )
    };
    for key in ["A", "B"] {
        let single = select(key);
        assert_eq!(single["manifest"], r["manifests"]["B"]);
        let manifest = read(case.0.path().join(single["manifest"].as_str().unwrap()));
        assert_eq!(manifest["configurationSets"][0]["name"], "B");
        assert_eq!(manifest["configurationSets"][1]["index"], 1);
        assert!(manifest["sha256"]
            .get("generated/Can_PBcfg_C.bin")
            .is_none());
    }
    case.edit("config/Os.abc", |v| {
        v["Task"]["PeriodMs"]["&variantSlots"][1]["value"] = json!(0)
    });
    assert_eq!(case.verify(0)["targets"].as_object().unwrap().len(), 2);
    case.edit("AutoBsw.abp", |v| v["sharedTargets"] = json!([["A", "C"]]));
    assert!(case.verify(2).to_string().contains("PeriodMs"));
}
#[test]
fn twenty_variants_produce_three_outputs_and_no_foreign_slots() {
    let case = Demo::new("loadable");
    let mut groups = vec![Vec::new(); 3];
    case.edit("AutoBsw.abp", |entry| {
        let v = &mut entry["variants"];
        let mut variants = json!({});
        for i in 0..20 {
            let name = format!("Car{i}");
            variants[&name] = v[if i % 2 == 0 { "A" } else { "B" }].clone();
            groups[i % 3].push(name);
        }
        *v = variants;
    });
    case.edit("AutoBsw.abp", |v| v["firmwareGroups"] = json!(groups));
    let r = case.run(
        &[
            "generate",
            "--all",
            "--project",
            "ecu/AutoBsw.abp",
            "--out",
            "out",
        ],
        0,
    );
    assert_eq!(r["manifests"].as_object().unwrap().len(), 3);
    for g in &groups {
        let m = read(case.0.path().join(r["manifests"][&g[0]].as_str().unwrap()));
        assert_eq!(m["firmwareVariants"], json!(g));
        assert_eq!(
            m["sha256"]
                .as_object()
                .unwrap()
                .keys()
                .filter(|s| s.ends_with(".bin"))
                .count(),
            g.len()
        );
        for (i, v) in g.iter().enumerate() {
            assert_eq!(m["configurationSets"][i]["name"], *v);
            assert_eq!(m["configurationSets"][i]["index"], i);
        }
    }
}
#[test]
fn refuse_oversize_bank_during_verify() {
    let case = Demo::new("loadable");
    let names: Vec<_> = (0..114).map(|i| format!("V{i}")).collect();
    case.edit("AutoBsw.abp", |entry| {
        let v = &mut entry["variants"];
        let binding = v["A"].clone();
        *v = json!({});
        for name in &names {
            v[name] = binding.clone();
        }
    });
    case.edit("AutoBsw.abp", |v| v["firmwareGroups"] = json!([names]));
    let r = case.run(
        &[
            "verify",
            "--variant",
            "V0",
            "--project",
            "ecu/AutoBsw.abp",
            "--format",
            "json",
        ],
        2,
    );
    assert!(r.to_string().contains("CAN_PB_SIZE"));
}
#[test]
fn invalid_firmware_members_are_rejected() {
    let case = Demo::new("loadable");
    for g in [
        json!([[]]),
        json!([["A", "A"]]),
        json!([["A", "B"], ["B"]]),
        json!([["Q"]]),
        json!(null),
    ] {
        case.edit("AutoBsw.abp", |v| v["firmwareGroups"] = g);
        assert!(case.verify(3).to_string().contains("firmwareGroups"));
    }
}
#[test]
fn binding_checks_are_local_to_firmware_even_for_static_modules() {
    let case = Demo::new("grouped");
    let r = case.run(
        &[
            "verify",
            "--project",
            "ecu/AutoBsw.abp",
            "--all",
            "--details",
        ],
        0,
    );
    assert_eq!(r["targets"]["A"]["effective"]["Os"]["Task"]["PeriodMs"], 10);
    assert_eq!(r["targets"]["D"]["effective"]["Os"]["Task"]["PeriodMs"], 20);
    case.edit("AutoBsw.abp", |v| {
        v["firmwareGroups"] = json!([["A", "C"], ["B", "D"]])
    });
    assert!(case.verify(2).to_string().contains("CONFIG_CLASS"));
    case.edit("AutoBsw.abp", |v| {
        v["modules"]["Can"]["configurationVariant"] = json!("linkTime");
        v["firmwareGroups"] = json!([["A", "B"]]);
    });
    assert!(case.verify(2).to_string().contains("CanControllerBaudRate"));
}
#[test]
fn static_bindings_use_macros_or_one_link_object() {
    for mode in ["precompile", "link"] {
        let case = Demo::new(mode);
        let path = case.generate();
        let m = read(path.join("manifest.json"));
        assert!(m.get("configurationSets").is_none());
        let h = fs::read_to_string(path.join("generated/Can_Cfg.h")).unwrap();
        let c = fs::read_to_string(path.join("generated/Can_Lcfg.c")).unwrap();
        assert_eq!(
            h.contains("#define CAN_CTRL0_KBPS 500u"),
            mode == "precompile"
        );
        assert_eq!(
            c.contains("const Can_ConfigType Can_LinkConfig ="),
            mode == "link"
        );
        assert!(m["sha256"]
            .as_object()
            .unwrap()
            .keys()
            .all(|s| !s.ends_with(".bin")));
    }
}
#[test]
fn only_selected_configuration_data_changes() {
    for (mode, file) in [
        ("selectable", "generated/Can_PBcfg.c"),
        ("loadable", "generated/Can_PBcfg_B.bin"),
    ] {
        let case = Demo::new(mode);
        let verified = case.verify(0);
        assert_eq!(verified["targets"].as_object().unwrap().len(), 2);
        assert!(verified["targets"]["B"].get("derived").is_none());
        let path = case.generate();
        let before = read(path.join("manifest.json"));
        assert_eq!(before["configurationSets"][0]["name"], "A");
        assert_eq!(before["configurationSets"][1]["name"], "B");
        case.edit("config/Can.abc", |v| {
            v["Controller"][0]["CanControllerBaudRate"]["&variantSlots"][1]["value"] = json!(125)
        });
        let next = case.generate();
        let after = read(next.join("manifest.json"));
        let changed: Vec<_> = before["sha256"]
            .as_object()
            .unwrap()
            .keys()
            .filter(|k| before["sha256"][k] != after["sha256"][k])
            .map(String::as_str)
            .collect();
        assert_eq!(changed, [file]);
        assert_eq!(
            before["sha256"].as_object().unwrap().len(),
            after["sha256"].as_object().unwrap().len()
        );
        if mode == "loadable" {
            let image = fs::read(next.join(file)).unwrap();
            assert_eq!(image.len(), 36);
            let words: Vec<_> = image
                .chunks_exact(4)
                .map(|w| u32::from_le_bytes(w.try_into().unwrap()))
                .collect();
            assert_eq!(words[0], 0x43414e01);
            assert_eq!(&words[2..8], &[125, 0, 0, 250, 0x322, 0x1fffffff]);
        } else {
            let c = fs::read_to_string(next.join(file)).unwrap();
            assert!(c.contains("Can_Config_A") && c.contains("Can_Config_B"));
        }
    }
}
#[test]
fn selected_a_cannot_hide_fixed_parameter_changes_in_b() {
    let case = Demo::new("selectable");
    let can = read(case.0.path().join("ecu/config/Can.abc"));
    case.edit("config/Os.abc", |v| {
        let slots = &mut v["Task"]["PeriodMs"]["&variantSlots"];
        *slots = can["Controller"][0]["CanControllerBaudRate"]["&variantSlots"].clone();
        slots[0]["value"] = json!(10);
        slots[1]["value"] = json!(20);
    });
    let r = case.verify(2);
    let issue = &r["diagnostics"][0];
    assert_eq!(issue["ruleId"], "CONFIG_CLASS", "{r}");
    assert_eq!(issue["variant"], "B");
    assert_eq!(issue["pointer"], "/Task/PeriodMs");
    let compact = case.run(
        &["verify", "--project", "ecu/AutoBsw.abp", "--format", "json"],
        2,
    );
    assert_eq!(
        compact["diagnostics"][0]["pointer"],
        "/Task/PeriodMs/&variantSlots/1/value"
    );
    case.run(
        &[
            "generate",
            "--project",
            "ecu/AutoBsw.abp",
            "--out",
            "out",
            "--variant",
            "A",
        ],
        2,
    );
    assert!(!case.0.path().join("out").exists());
}
#[test]
fn variable_value_does_not_enable_variable_multiplicity() {
    let case = Demo::new("loadable");
    case.edit("config/Can.abc", |v| {
        let leaf = &mut v["Controller"][0]["CanControllerBaudRate"];
        leaf["&variantCondition"] = leaf["&variantSlots"][0]["condition"].clone();
        leaf.as_object_mut().unwrap().remove("&variantSlots");
    });
    let r = case.verify(2);
    assert!(
        r["diagnostics"]
            .as_array()
            .unwrap()
            .iter()
            .any(|d| d["ruleId"] == "CONFIG_CLASS"),
        "{r}"
    );
}
#[test]
fn reject_unsupported_module_mode_and_invalid_can_values() {
    let case = Demo::new("selectable");
    case.edit("AutoBsw.abp", |v| {
        v["modules"]["Os"]["configurationVariant"] = json!("postBuildSelectable")
    });
    assert!(case
        .verify(3)
        .to_string()
        .contains("unsupported configurationVariant"));
    let case = Demo::new("loadable");
    case.edit("config/Can.abc", |v| {
        v["Controller"][0]["CanControllerBaudRate"]["&variantSlots"][1]["value"] = json!(333)
    });
    assert!(case.verify(2).to_string().contains("CanControllerBaudRate"));
    let case = Demo::new("selectable");
    case.edit("config/Can.abc", |v| {
        v["Controller"][0]["Hrh"]["value"] = json!(2)
    });
    assert!(case.verify(2).to_string().contains("CAN_HOH"));
}
