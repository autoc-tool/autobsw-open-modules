mod common;

use serde_json::{json, Value as V};
use std::{fs, path::Path};
use tempfile::{tempdir, TempDir};

fn invoke(dir: &Path, args: &[&str], code: i32) -> String {
    let out = common::command(dir).args(args).output().unwrap();
    assert_eq!(out.status.code(), Some(code), "{out:?}");
    String::from_utf8(out.stdout).unwrap().trim_end().to_owned()
}
fn cli(dir: &Path, args: &[&str], code: i32) -> V {
    serde_json::from_str(&invoke(dir, args, code)).unwrap()
}
fn verify_text(dir: &Path, code: i32) -> String {
    invoke(
        dir,
        &["verify", "--project", "ecu/AutoBsw.abp", "--all"],
        code,
    )
}
fn project() -> TempDir {
    let tmp = tempdir().unwrap();
    cli(
        tmp.path(),
        &[
            "init",
            "--template",
            concat!(env!("CARGO_MANIFEST_DIR"), "/examples/scm7/AutoBsw.abp"),
            "--out",
            "ecu",
        ],
        0,
    );
    tmp
}
fn edit(dir: &Path, file: &str, f: impl FnOnce(&mut V)) {
    let path = dir.join("ecu").join(file);
    let mut v = serde_json::from_slice(&fs::read(&path).unwrap()).unwrap();
    f(&mut v);
    fs::write(path, serde_json::to_vec_pretty(&v).unwrap()).unwrap();
}
fn verify(dir: &Path, expected: i32) -> V {
    cli(
        dir,
        &[
            "verify",
            "--project",
            "ecu/AutoBsw.abp",
            "--all",
            "--details",
        ],
        expected,
    )
}
fn generate(dir: &Path, v: &str, out: &str, expected: i32) -> V {
    cli(
        dir,
        &[
            "generate",
            "--project",
            "ecu/AutoBsw.abp",
            "--variant",
            v,
            "--out",
            out,
            "--format",
            "json",
        ],
        expected,
    )
}
fn has(result: &V, rule: &str) {
    assert!(
        result["diagnostics"]
            .as_array()
            .unwrap()
            .iter()
            .any(|d| d["ruleId"] == rule),
        "{result}"
    )
}
fn compact(d: &Path, code: i32) -> V {
    cli(
        d,
        &[
            "verify",
            "--project",
            "ecu/AutoBsw.abp",
            "--all",
            "--format",
            "json",
        ],
        code,
    )
}

#[test]
fn project_with_inline_variants_uses_abp_and_abc_and_preserves_arxml() {
    let temp = project();
    let d = temp.path();
    let args = ["verify", "--project", "ecu/AutoBsw.abp", "--all"];
    let entry: V = serde_json::from_slice(&fs::read(d.join("ecu/AutoBsw.abp")).unwrap()).unwrap();
    assert_eq!(
        entry["variants"]["B"]["postBuildBindings"]["/Variants/Trim"],
        "1"
    );
    assert_eq!(fs::read_dir(d.join("ecu")).unwrap().count(), 3);
    let result = generate(d, "A", "out", 0);
    let manifest: V =
        serde_json::from_slice(&fs::read(d.join(result["manifest"].as_str().unwrap())).unwrap())
            .unwrap();
    assert_eq!(manifest["inputs"].as_object().unwrap().len(), 4);
    assert!(manifest["inputs"]["AutoBsw.abp"].is_string());
    assert!(manifest["inputs"]["system.arxml"].is_string());
    assert!(d.join("ecu/system.arxml").is_file());
    for m in entry["modules"].as_object().unwrap().values() {
        let file = m["config"].as_str().unwrap();
        assert!(file.ends_with(".abc"));
        assert!(manifest["inputs"][file].is_string());
        let data: V = serde_json::from_slice(&fs::read(d.join("ecu").join(file)).unwrap()).unwrap();
        assert_eq!(data["&url"], m["root"]);
    }
    fs::copy(d.join("ecu/AutoBsw.abp"), d.join("ecu/entry.json")).unwrap();
    assert!(invoke(d, &["verify", "--project", "ecu/entry.json", "--all"], 3).contains(".abp"));
    edit(d, "AutoBsw.abp", |x| x["variants"] = json!("variants.json"));
    assert!(invoke(d, &args, 3).contains("/variants"));
    edit(d, "AutoBsw.abp", |x| {
        x["variants"] = entry["variants"].clone();
        x["modules"]["Os"]["config"] = json!("config/Os.json");
    });
    assert!(invoke(d, &args, 3).contains(".abc"));
}

#[test]
fn default_project_needs_no_variant_file_or_selector() {
    let tmp = tempdir().unwrap();
    let d = tmp.path();
    cli(d, &["init", "--out", "ecu"], 0);
    let entry: V = serde_json::from_slice(&fs::read(d.join("ecu/AutoBsw.abp")).unwrap()).unwrap();
    assert!(entry.get("variants").is_none());
    assert_eq!(fs::read_dir(d.join("ecu")).unwrap().count(), 3);
    for name in ["Os", "Can"] {
        assert!(
            !fs::read_to_string(d.join(format!("ecu/config/{name}.abc")))
                .unwrap()
                .contains("&variantSlots")
        );
    }
    let check = ["verify", "--project", "ecu/AutoBsw.abp"];
    let gen = ["generate", "--project", "ecu/AutoBsw.abp", "--out", "out"];
    assert_eq!(invoke(d, &check, 0), "OK");
    assert_eq!(verify_text(d, 0), "OK");
    edit(d, "config/Os.abc", |x| {
        x["Task"]["PeriodMs"]["value"] = json!(0)
    });
    assert_eq!(
        invoke(d, &check, 2),
        "/Os/Task/PeriodMs/value = 0 - Expected an integer in 1..1000000"
    );
    let compact = cli(
        d,
        &["verify", "--project", "ecu/AutoBsw.abp", "--format", "json"],
        2,
    );
    let issue = &compact["diagnostics"][0];
    assert_eq!(issue["pointer"], "/Task/PeriodMs/value");
    assert!(issue.get("variants").is_none());
    has(&cli(d, &gen, 2), "VALUE_RANGE");
    assert!(!d.join("out").exists());
    edit(d, "config/Os.abc", |x| {
        x["Task"]["PeriodMs"]["value"] = json!(25)
    });
    let details = cli(
        d,
        &["verify", "--project", "ecu/AutoBsw.abp", "--details"],
        0,
    );
    assert_eq!(
        details["targets"]["default"]["effective"]["Os"]["Task"]["PeriodMs"],
        25
    );
    let r = cli(d, &gen, 0);
    let file = d.join(r["manifest"].as_str().unwrap());
    let manifest: V = serde_json::from_slice(&fs::read(&file).unwrap()).unwrap();
    assert!(manifest["inputs"]["AutoBsw.abp"].is_string());
    assert_eq!(manifest["effective"]["Os"]["Task"]["PeriodMs"], 25);
    assert!(
        fs::read_to_string(file.parent().unwrap().join("generated/Os_Cfg.h"))
            .unwrap()
            .contains("PERIOD_TICKS 25u")
    );
    assert_eq!(cli(d, &gen, 0)["manifest"], r["manifest"]);
}

#[test]
fn explicit_variant_inputs_never_fall_back_to_plain_configuration() {
    let tmp = tempdir().unwrap();
    let d = tmp.path();
    cli(d, &["init", "--out", "ecu"], 0);
    let args = ["verify", "--project", "ecu/AutoBsw.abp"];
    assert!(invoke(
        d,
        &[
            "verify",
            "--project",
            "ecu/AutoBsw.abp",
            "--variant",
            "default"
        ],
        3
    )
    .contains("no variants"));
    edit(d, "AutoBsw.abp", |x| {
        x["sharedTargets"] = json!([["default"]])
    });
    assert!(invoke(d, &args, 3).contains("sharedTargets"));
    edit(d, "AutoBsw.abp", |x| {
        x.as_object_mut().unwrap().remove("sharedTargets");
        x["variants"] = json!({});
    });
    assert!(invoke(d, &args, 3).contains("invalid variant"));
    for value in [
        V::Null,
        json!([]),
        json!({"A":false}),
        json!("external.abp"),
    ] {
        edit(d, "AutoBsw.abp", |x| x["variants"] = value);
        assert!(invoke(d, &args, 3).contains("/variants"));
    }
    edit(d, "AutoBsw.abp", |x| x["variants"] = json!({"default":{}}));
    assert!(invoke(d, &args, 3).contains("--variant"));
    edit(d, "config/Os.abc", |x| {
        x["Task"]["PeriodMs"]["value"] = json!(0)
    });
    assert!(verify_text(d, 2).starts_with("[default] /Os/Task/"));
}

#[test]
fn missing_variant_declaration_does_not_select_a_display_value() {
    let tmp = project();
    let d = tmp.path();
    edit(d, "AutoBsw.abp", |x| {
        x.as_object_mut().unwrap().remove("variants");
    });
    let text = invoke(d, &["verify", "--project", "ecu/AutoBsw.abp"], 2);
    assert!(text.contains("/Os/Task/PeriodMs/&variantSlots"), "{text}");
    assert!(!text.contains("default"));
    assert!(text.contains("/Variants/Trim"));
    has(
        &cli(
            d,
            &["generate", "--project", "ecu/AutoBsw.abp", "--out", "out"],
            2,
        ),
        "VARIANT_UNBOUND",
    );
    assert!(!d.join("out").exists());
}

#[test]
fn verify_defaults_to_short_text_without_ids_or_filenames() {
    let tmp = project();
    let d = tmp.path();
    assert_eq!(verify_text(d, 0), "OK");
    assert_eq!(invoke(d, &["verify", "--all"], 3), "missing --project");
    edit(d, "config/Os.abc", |x| {
        x["Task"]["PeriodMs"]["&variantSlots"][1]["value"] = json!(0);
    });
    assert_eq!(
        verify_text(d, 2),
        "[B] /Os/Task/PeriodMs/&variantSlots/1/value = 0 - Expected an integer in 1..1000000"
    );
    edit(d, "config/Os.abc", |x| {
        x["Counter"]["TickUs"]["value"] = json!(0)
    });
    let output = verify_text(d, 2);
    assert_eq!(output.lines().count(), 2);
    assert!(
        output.contains("[A,B] /Os/Counter/TickUs/value = 0 - Expected an integer in 1..1000000")
    );
    assert!(!output.contains(".abc") && !output.contains("VALUE_RANGE"));
}

#[test]
fn compact_verify_points_to_editable_values_and_groups_equal_errors() {
    let tmp = project();
    let d = tmp.path();
    assert_eq!(compact(d, 0), json!({"ok":true}));
    edit(d, "config/Os.abc", |x| {
        x["Task"]["PeriodMs"]["&variantSlots"][1]["value"] = json!(0);
    });
    assert_eq!(
        compact(d, 2),
        json!({"ok":false,"diagnostics":[{
            "file":"config/Os.abc","ruleId":"VALUE_RANGE","variants":["B"],
            "pointer":"/Task/PeriodMs/&variantSlots/1/value","actual":0,"message":"Expected an integer in 1..1000000"
        }]})
    );
    edit(d, "config/Os.abc", |x| {
        x["Task"]["PeriodMs"]["&variantSlots"][1]["value"] = json!(20);
        x["Counter"]["TickUs"]["value"] = json!(0);
    });
    let r = compact(d, 2);
    assert_eq!(r["diagnostics"].as_array().unwrap().len(), 1);
    assert_eq!(r["diagnostics"][0]["variants"], json!(["A", "B"]));
    assert_eq!(r["diagnostics"][0]["pointer"], "/Counter/TickUs/value");
    assert_eq!(verify(d, 2)["diagnostics"].as_array().unwrap().len(), 2);
}

#[test]
fn compact_verify_explains_choices_and_escapes_keys() {
    let tmp = project();
    let d = tmp.path();
    edit(d, "config/Can.abc", |x| {
        x["Controller"][0]["Mode"]["$choice"] = json!("Invalid");
        x["a/b~"] = json!("未知".repeat(60));
    });
    let r = compact(d, 2);
    let rows = r["diagnostics"].as_array().unwrap();
    let choice = rows
        .iter()
        .find(|x| x["pointer"] == "/Controller/0/Mode/$choice")
        .unwrap();
    assert_eq!(choice["actual"], "Invalid");
    let msg = choice["message"].as_str().unwrap();
    assert!(msg.contains("Polling") && msg.contains("Interrupt"));
    let extra = rows.iter().find(|x| x["pointer"] == "/a~1b~0").unwrap();
    assert_eq!(extra["actual"].as_str().unwrap().chars().count(), 81);
}

#[test]
fn queries_are_removed_and_details_is_verify_only() {
    let tmp = tempdir().unwrap();
    for name in ["modules", "resolve", "rules"] {
        let r = cli(tmp.path(), &[name], 3);
        assert!(r["diagnostics"][0]["message"]
            .as_str()
            .unwrap()
            .starts_with("autobsw init|verify|"));
    }
    assert!(cli(tmp.path(), &["generate", "--details"], 3)
        .to_string()
        .contains("unknown argument"));
}

#[test]
fn two_targets_and_read_only_system() {
    let tmp = project();
    let d = tmp.path();
    let path = d.join("ecu/system.arxml");
    let before = fs::read(&path).unwrap();
    let result = verify(d, 0);
    let a = &result["targets"]["A"];
    let b = &result["targets"]["B"];
    assert_eq!(a["effective"]["Os"]["Task"]["PeriodMs"], 10);
    assert_eq!(b["effective"]["Os"]["Task"]["PeriodMs"], 20);
    assert_eq!(b["effective"]["Can"]["Controller"][0]["Hth"], 1);
    for target in [a, b] {
        let counter = &target["references"]["/AutoBsw/Os/Periodic/CounterRef"];
        assert_eq!(counter["&leafKind"], "ref");
        assert_eq!(counter["value"], "/AutoBsw/Os/SystemTimer");
        assert_eq!(
            target["effective"]["Os"]["Task"]["CounterRef"],
            counter["value"]
        );
        assert_eq!(
            target["resolvedRefs"]["/AutoBsw/Os/SystemTimer"],
            json!({"instance":"Os", "pointer":"/Counter"})
        );
    }
    assert!(a.get("derived").is_none() && b.get("external").is_none());
    let m = generate(d, "B", "out", 0);
    assert_eq!(m["targets"]["B"]["derived"]["Os"]["ticks"], 20);
    assert_eq!(
        m["targets"]["B"]["derived"]["Can"]["controllers"][0]["hth"],
        1
    );
    let dest = d.join(m["manifest"].as_str().unwrap());
    let parent = dest.parent().unwrap();
    assert!(fs::read_to_string(parent.join("generated/Can_Cfg.h"))
        .unwrap()
        .contains("CAN_CTRL0_HTH 1u"));
    assert!(fs::read_to_string(parent.join("generated/Os_Cfg.h"))
        .unwrap()
        .contains("PERIOD_TICKS 20u"));
    assert!(!parent
        .join("runtime/components/autoc_mcal/Can/include/Can_Cfg.h")
        .exists());
    assert_eq!(before, fs::read(path).unwrap());
}
#[test]
fn isolated_variant_and_shared_delivery() {
    let tmp = project();
    let d = tmp.path();
    edit(d, "config/Can.abc", |x| {
        x["Controller"][0]["Hth"]["&variantSlots"][1]["value"] = json!(2)
    });
    let short = compact(d, 2);
    let issue = &short["diagnostics"][0];
    let text = verify_text(d, 2);
    assert!(text.starts_with("[B] /Can/Controller/1/Hth/value = 2 - Duplicate Hth handle"));
    assert!(text.contains("/Can/Controller/0/Hth/&variantSlots/1/value"));
    assert!(!text.contains(".abc"));
    assert_eq!(issue["pointer"], "/Controller/1/Hth/value");
    assert_eq!(
        issue["related"],
        json!(["/Controller/0/Hth/&variantSlots/1/value"])
    );
    assert_eq!(issue["actual"], 2);
    let res = verify(d, 2);
    has(&res, "CAN_HANDLE_DUPLICATE");
    let diag = &res["diagnostics"][0];
    assert_eq!(diag["variant"], "B");
    assert_eq!(diag["pointer"], "/Controller/1/Hth");
    assert_eq!(diag["related"][0], "/Controller/0/Hth");
    generate(d, "A", "ok", 0);
    generate(d, "B", "bad", 2);
    assert!(!d.join("bad").exists());
    edit(d, "AutoBsw.abp", |x| {
        x["sharedTargets"] = json!([["A", "B"]])
    });
    generate(d, "A", "shared", 2);
}
#[test]
fn target_reference_scope() {
    let tmp = project();
    let d = tmp.path();
    edit(d, "config/Os.abc", |x| {
        let task = &mut x["Task"];
        let mut slots = task["PeriodMs"]["&variantSlots"].clone();
        slots[0]["value"] = task["CounterRef"]["value"].clone();
        slots[1]["value"] = json!("/AutoBsw/Os/Missing");
        task["CounterRef"]["&variantSlots"] = slots;
    });
    generate(d, "A", "out", 0);
    has(&generate(d, "B", "out", 2), "REF_TARGET")
}
#[test]
fn required_candidate_is_unique() {
    let tmp = project();
    let d = tmp.path();
    edit(d, "config/Os.abc", |x| {
        let slots = x["Task"]["PeriodMs"]["&variantSlots"]
            .as_array_mut()
            .unwrap();
        slots[1] = slots[0].clone()
    });
    let r = verify(d, 2);
    has(&r, "VARIANT_AMBIGUOUS");
    has(&r, "VARIANT_MISSING");
    edit(d, "AutoBsw.abp", |x| {
        x["variants"]["A"]["postBuildBindings"] = json!({})
    });
    has(&verify(d, 2), "VARIANT_UNBOUND");
    let text = verify_text(d, 2);
    assert!(text.contains("[A] /variants/A/postBuildBindings/~1Variants~1Trim"));
    assert!(text.contains("[B] /Os/Task/PeriodMs/&variantSlots"));
    let short = compact(d, 2);
    let errors = short["diagnostics"].as_array().unwrap();
    assert_eq!(errors.len(), 2);
    let missing = errors
        .iter()
        .find(|v| v["ruleId"] == "VARIANT_UNBOUND")
        .unwrap();
    assert_eq!(missing["variants"], json!(["A"]));
    assert_eq!(missing["file"], "AutoBsw.abp");
    assert_eq!(
        missing["pointer"],
        "/variants/A/postBuildBindings/~1Variants~1Trim"
    );
    assert!(errors
        .iter()
        .any(|v| v["ruleId"] == "VARIANT_MISSING" && v["variants"] == json!(["B"])));
}
#[test]
fn choice_precision_index_and_reference_type() {
    let tmp = project();
    let d = tmp.path();
    edit(d, "config/Can.abc", |x| {
        x["Controller"][0]["Mode"]["$choice"] = json!("Other");
        x["Controller"][1]["$attr"]["$index"] = V::Null;
    });
    edit(d, "config/Os.abc", |x| {
        x["Task"]["StackBytes"]["value"] = json!(9007199254740993u64);
        x["Task"]["CounterRef"]["value"] = json!("/AutoBsw/Can/Can0");
    });
    let r = verify(d, 2);
    for k in ["CHOICE", "INTEGER_EXACT", "INDEX", "REF_TARGET"] {
        has(&r, k)
    }
}
#[test]
fn tick_stack_and_callback() {
    let tmp = project();
    let d = tmp.path();
    edit(d, "config/Os.abc", |x| {
        x["Task"]["StackBytes"]["value"] = json!(65528)
    });
    verify(d, 0);
    edit(d, "config/Os.abc", |x| {
        x["Task"]["StackBytes"]["value"] = json!(65533);
        x["Counter"]["TickUs"]["value"] = json!(3000);
        x["Task"]["Callback"]["value"] = json!("App_X();");
        x["Task"]["EventMask"]["value"] = json!(3)
    });
    let r = verify(d, 2);
    for k in [
        "OS_STACK_RANGE",
        "OS_TICK_PERIOD",
        "OS_EVENT",
        "OS_CALLBACK",
    ] {
        has(&r, k)
    }
}
#[test]
fn duplicate_or_missing_input() {
    let tmp = project();
    let d = tmp.path();
    fs::write(d.join("ecu/AutoBsw.abp"), r#"{"variants":{"A":{},"A":{}}}"#).unwrap();
    assert!(verify(d, 3).to_string().contains("duplicate JSON key"));
    let tmp = project();
    let d = tmp.path();
    edit(d, "AutoBsw.abp", |x| x["system"] = json!(["missing.arxml"]));
    assert!(verify(d, 3).to_string().contains("missing.arxml"));
}
#[test]
fn deterministic_and_non_destructive() {
    let tmp = project();
    let d = tmp.path();
    let run = |dir| d.join(generate(d, "A", dir, 0)["manifest"].as_str().unwrap());
    let first = run("first");
    let other = run("other");
    assert_eq!(fs::read(&first).unwrap(), fs::read(other).unwrap());
    assert_eq!(first, run("first"));
    let file = first.parent().unwrap().join("generated/Can_Cfg.h");
    fs::write(&file, "local edit").unwrap();
    generate(d, "A", "first", 3);
    assert_eq!(fs::read_to_string(file).unwrap(), "local edit");
    edit(d, "config/Can.abc", |x| {
        x["Controller"][0]["Id"]["value"] = json!(55)
    });
    generate(d, "A", "first", 2);
    assert!(first.exists());
    cli(d, &["init", "--out", "ecu"], 3);
}
#[test]
fn change_a_only_and_ignore_display_value() {
    let tmp = project();
    let d = tmp.path();
    edit(d, "config/Os.abc", |x| {
        let p = &mut x["Task"]["PeriodMs"];
        p["value"] = json!(97);
        p["&variantSlots"][0]["value"] = json!(25)
    });
    let v = verify(d, 0);
    assert_eq!(v["targets"]["A"]["effective"]["Os"]["Task"]["PeriodMs"], 25);
    assert_eq!(v["targets"]["B"]["effective"]["Os"]["Task"]["PeriodMs"], 20)
}

fn multi() -> TempDir {
    let d = tempdir().unwrap();
    cli(
        d.path(),
        &[
            "init",
            "--template",
            concat!(env!("CARGO_MANIFEST_DIR"), "/examples/multi/AutoBsw.abp"),
            "--out",
            "ecu",
        ],
        0,
    );
    d
}

#[test]
fn routes_use_instance_paths_and_local_ids() {
    let tmp = multi();
    let d = tmp.path();
    let r = generate(d, "Demo", "out", 0);
    let instances = &r["targets"]["Demo"]["instances"];
    assert_eq!(instances.as_object().unwrap().len(), 3);
    assert_eq!(instances["Mem_Internal"]["definitionRoot"], "/AutoBsw/Mem");
    assert_eq!(instances["Mem_External"]["root"], "/AutoBsw/Mem_External");
    let config = &r["targets"]["Demo"]["derived"];
    let routes = &config["MemAcc"]["routes"];
    assert_eq!(routes[0]["driver"], "Mem_Internal");
    assert_eq!(routes[0]["id"], 0);
    assert_eq!(routes[2]["driver"], "Mem_External");
    assert_eq!(routes[2]["id"], 0);
    assert_eq!(routes[1]["id"], 1);
    let path = d.join(r["manifest"].as_str().unwrap());
    let header = |name: &str| {
        fs::read_to_string(
            path.parent()
                .unwrap()
                .join(format!("generated/{name}_Cfg.h")),
        )
        .unwrap()
    };
    assert!(header("Mem_Internal").contains("Mem_Internal_DEVICE_COUNT 1u"));
    assert!(header("Mem_External").contains("Mem_External_DEVICE_COUNT 2u"));
    assert!(header("MemAcc").contains("MemAcc_ROUTE_1_DEVICE Mem_External_DEVICE_1_ID"));
}

#[test]
fn duplicate_ids_are_scoped_to_the_right_instance() {
    let tmp = multi();
    let d = tmp.path();
    edit(d, "config/Mem_External.abc", |v| {
        v["MemInstance"][1]["MemInstanceId"]["value"] = json!(0)
    });
    let r = generate(d, "Demo", "bad", 2);
    let e = r["diagnostics"]
        .as_array()
        .unwrap()
        .iter()
        .find(|v| v["ruleId"] == "MEM_INSTANCE_DUPLICATE")
        .unwrap();
    assert_eq!(e["module"], "Mem_External");
    assert_eq!(e["file"], "config/Mem_External.abc");
    assert!(!d.join("bad").exists());
}

#[test]
fn references_follow_the_selected_variant() {
    let tmp = multi();
    let d = tmp.path();
    edit(
        d,
        "AutoBsw.abp",
        |v| v["variants"] = json!({"A":{"postBuildBindings":{"/Trim":"0"}},"B":{"postBuildBindings":{"/Trim":"1"}}}),
    );
    edit(d, "config/Mem_External.abc", |v| {
        v["MemInstance"][0]["&variantCondition"] =
            json!({"kind":"postBuild","pbTerms":[{"criterionPath":"/Trim","value":"0"}]})
    });
    has(&generate(d, "B", "bad", 2), "REF_TARGET");
    edit(d, "config/MemAcc.abc", |v| {
        v["MemAccAddressAreaConfiguration"][0]["MemAccSubAddressAreaConfiguration"]
            .as_array_mut()
            .unwrap()
            .pop();
    });
    for (variant, i) in [("A", 1), ("B", 0)] {
        let r = generate(d, variant, "out", 0);
        let row = &r["targets"][variant]["derived"]["MemAcc"]["routes"][1];
        assert_eq!(row["device"], i);
        assert_eq!(row["id"], 1);
    }
}

#[test]
fn cross_type_and_missing_driver_references_fail() {
    let tmp = multi();
    let d = tmp.path();
    for path in [
        "/AutoBsw/MemAcc/Area0",
        "/AutoBsw/Mem_Internal/Flash0",
        "/AutoBsw/Mem_Unknown/Flash0/Batch0",
    ] {
        edit(d, "config/MemAcc.abc", |v| {
            v["MemAccAddressAreaConfiguration"][0]["MemAccSubAddressAreaConfiguration"][0]
                ["MemAccSectorBatchRef"]["value"] = json!(path)
        });
        has(&verify(d, 2), "REF_TARGET");
    }
}
