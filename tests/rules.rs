mod common;

use serde_json::{json, Value};
use std::{fs, path::Path};
use tempfile::{tempdir, TempDir};

fn write(path: &Path, v: &Value) {
    fs::write(path, serde_json::to_vec_pretty(v).unwrap()).unwrap();
}

fn run(dir: &Path, args: &[&str], expected: i32) -> Value {
    let out = common::command(dir)
        .args(args)
        .args([
            "--project",
            "AutoBsw.abp",
            "--modules",
            "modules",
            "--format",
            "json",
        ])
        .output()
        .unwrap();
    assert_eq!(
        out.status.code(),
        Some(expected),
        "{} {}",
        String::from_utf8_lossy(&out.stdout),
        String::from_utf8_lossy(&out.stderr)
    );
    serde_json::from_slice(&out.stdout).unwrap()
}

fn verify_text(dir: &Path, code: i32) -> String {
    let output = common::command(dir)
        .args([
            "verify",
            "--project",
            "AutoBsw.abp",
            "--modules",
            "modules",
            "--all",
        ])
        .output()
        .unwrap();
    assert_eq!(output.status.code(), Some(code));
    String::from_utf8(output.stdout).unwrap()
}

fn fixture() -> TempDir {
    let tmp = tempdir().unwrap();
    let d = tmp.path();
    let pkg = d.join("modules/PULSE_1.0.0");
    fs::create_dir_all(&pkg).unwrap();
    let xml = r#"<AUTOSAR xmlns="http://autosar.org/schema/r4.0"><AR-PACKAGE><SHORT-NAME>Vendor</SHORT-NAME>
    <ECUC-MODULE-DEF><SHORT-NAME>Pulse</SHORT-NAME><LOWER-MULTIPLICITY>1</LOWER-MULTIPLICITY><UPPER-MULTIPLICITY>1</UPPER-MULTIPLICITY>
    <CONTAINERS><ECUC-PARAM-CONF-CONTAINER-DEF><SHORT-NAME>Channel</SHORT-NAME><LOWER-MULTIPLICITY>1</LOWER-MULTIPLICITY><UPPER-MULTIPLICITY>8</UPPER-MULTIPLICITY>
    <PARAMETERS><ECUC-INTEGER-PARAM-DEF><SHORT-NAME>Id</SHORT-NAME><LOWER-MULTIPLICITY>1</LOWER-MULTIPLICITY><UPPER-MULTIPLICITY>1</UPPER-MULTIPLICITY>
    <MIN>0</MIN><MAX>255</MAX></ECUC-INTEGER-PARAM-DEF></PARAMETERS></ECUC-PARAM-CONF-CONTAINER-DEF></CONTAINERS>
    </ECUC-MODULE-DEF></AR-PACKAGE></AUTOSAR>"#;
    fs::write(pkg.join("Pulse.arxml"), xml).unwrap();
    use sha2::{Digest, Sha256};
    write(
        &pkg.join("module.json"),
        &json!({"name":"Pulse","version":"1.0.0","apiVersion":1,"rules":"rules.json","definition":"Pulse.arxml","files":{"Pulse.arxml":format!("{:x}",Sha256::digest(xml.as_bytes()))}}),
    );
    write(
        &d.join("AutoBsw.abp"),
        &json!({"formatVersion":2,"variants":{"A":{"postBuildBindings":{"/Trim":"0"}},"B":{"postBuildBindings":{"/Trim":"1"}}},"modules":{"Pulse":{"version":"1.0.0","root":"/Demo/Pulse","config":"Pulse.abc"}}}),
    );
    let mut rows = vec![];
    for (i, id) in [1, 2, 2].into_iter().enumerate() {
        let url = format!("/Demo/Pulse/Ch{i}");
        rows.push(
            json!({"&url":url,"Id":{"&url":format!("{url}/Id"),"&leafKind":"var","value":id}}),
        );
    }
    rows[0]["&variantCondition"] =
        json!({"kind":"postBuild","pbTerms":[{"criterionPath":"/Trim","value":"0"}]});
    write(
        &d.join("Pulse.abc"),
        &json!({"&url":"/Demo/Pulse","Channel":rows}),
    );
    write(&pkg.join("rules.json"), &json!([]));
    tmp
}
const RULES: &str = "modules/PULSE_1.0.0/rules.json";

#[test]
#[cfg_attr(not(feature = "licensed"), ignore = "Requires a test module license")]
fn verify_is_independent_of_generation_assets() {
    use sha2::{Digest, Sha256};
    let tmp = fixture();
    let d = tmp.path();
    let pkg = d.join("modules/PULSE_1.0.0");
    let path = pkg.join("module.json");
    let mut spec: Value = serde_json::from_slice(&fs::read(&path).unwrap()).unwrap();
    spec["derive"] = json!("derive.json.j2");
    spec["templates"] = json!({"output.c.j2":"generated/Pulse.c"});
    let verify = || {
        let result = run(d, &["verify", "--variant", "B", "--details"], 0);
        let target = &result["targets"]["B"];
        assert!(
            target.is_object()
                && target.get("derived").is_none()
                && target.get("external").is_none()
        );
        assert!(!d.join("out").exists());
    };
    let generate = ["generate", "--variant", "B", "--out", "out"];
    let broken = "{%";
    for name in ["derive.json.j2", "output.c.j2"] {
        spec["files"][name] = json!(format!("{:x}", Sha256::digest(broken)));
    }
    write(&path, &spec);
    verify();
    run(d, &generate, 3);
    for name in ["derive.json.j2", "output.c.j2"] {
        fs::write(pkg.join(name), broken).unwrap();
    }
    verify();
    assert_eq!(
        run(d, &generate, 2)["diagnostics"][0]["ruleId"],
        "MODULE_DERIVE"
    );
    let valid = r#"{"derived":{"count":{{ current.Channel|length }}}}"#;
    fs::write(pkg.join("derive.json.j2"), valid).unwrap();
    spec["files"]["derive.json.j2"] = json!(format!("{:x}", Sha256::digest(valid)));
    write(&path, &spec);
    verify();
    assert_eq!(
        run(d, &generate, 2)["diagnostics"][0]["ruleId"],
        "TEMPLATE_RENDER"
    );
    assert!(!d.join("out").exists());
}

#[test]
#[cfg_attr(not(feature = "licensed"), ignore = "Requires a test module license")]
fn rule_reload_scopes_and_source_positions() {
    let tmp = fixture();
    let d = tmp.path();
    let args = ["generate", "--variant", "B", "--out", "out"];
    let before = run(d, &args, 0);
    write(
        &d.join(RULES),
        &json!([
            {"id":"DUP","pointer":"/Channel/*/Id","when":"variant == 'B' and parent.Id == value","unique":true,"message":"duplicate {{ value }} in {{ module }}"},
            {"id":"OFF","pointer":"","enabled":false,"assert":"false","message":"disabled"}
        ]),
    );
    let short = run(d, &["verify", "--variant", "B"], 2);
    assert_eq!(short["diagnostics"][0]["ruleId"], "DUP");
    assert_eq!(short["diagnostics"][0]["pointer"], "/Channel/2/Id/value");
    assert_eq!(
        short["diagnostics"][0]["related"],
        json!(["/Channel/1/Id/value"])
    );
    let rejected = run(d, &["generate", "--variant", "B", "--out", "bad"], 2);
    assert!(!d.join("bad").exists());
    let diag = &rejected["diagnostics"][0];
    assert_eq!(diag["ruleId"], "DUP");
    assert_eq!(diag["message"], "duplicate 2 in Pulse");
    assert_eq!(diag["pointer"], "/Channel/2/Id");
    assert_eq!(diag["logicalPath"], "/Demo/Pulse/Ch2/Id");
    assert_eq!(diag["related"], json!(["/Channel/1/Id"]));
    run(d, &["verify", "--variant", "A"], 0);
    write(&d.join(RULES), &json!([]));
    assert_eq!(before["manifest"], run(d, &args, 0)["manifest"]);
}

#[test]
#[cfg_attr(not(feature = "licensed"), ignore = "Requires a test module license")]
fn warnings_and_infos_are_visible_without_blocking_generation() {
    let tmp = fixture();
    let d = tmp.path();
    write(
        &d.join(RULES),
        &json!([
            {"id":"COUNT","severity":"warning","pointer":"/Channel","assert":"value|length == 3","message":"channel count"},
            {"id":"NOTE","severity":"info","pointer":"","when":"bindings.postBuildBindings['/Trim'] == '1'","assert":"false","message":"{{ variant }}"}
        ]),
    );
    let r = run(d, &["generate", "--variant", "B", "--out", "out"], 0);
    let compact = run(d, &["verify", "--variant", "B"], 0);
    let text = verify_text(d, 0);
    assert_eq!(
        text.lines().collect::<Vec<_>>(),
        [
            "[B] Warning /Pulse/Channel - channel count",
            "[B] Info /Pulse - B"
        ]
    );
    assert_eq!(compact["diagnostics"][0]["severity"], "warning");
    assert_eq!(compact["diagnostics"][1]["severity"], "info");
    assert!(compact.get("targets").is_none());
    assert_eq!(r["diagnostics"][0]["severity"], "warning");
    assert_eq!(r["diagnostics"][1]["message"], "B");
    assert!(d.join(r["manifest"].as_str().unwrap()).is_file());
    assert_eq!(run(d, &["verify", "--variant", "A"], 0), json!({"ok":true}));
}

#[test]
#[cfg_attr(not(feature = "licensed"), ignore = "Requires a test module license")]
fn compact_verify_prioritizes_errors_and_counts_omitted_groups() {
    let tmp = fixture();
    let d = tmp.path();
    let mut rules:Vec<_>=(0..11).map(|i|json!({"id":format!("WARN_{i}"),"severity":"warning","pointer":"","assert":"false","message":"warning"})).collect();
    rules.push(json!({"id":"FAIL","pointer":"","assert":"false","message":"错误".repeat(120)}));
    write(&d.join(RULES), &json!(rules));
    let r = run(d, &["verify", "--all"], 2);
    assert_eq!(r["diagnostics"].as_array().unwrap().len(), 10);
    assert_eq!(r["omitted"], 2);
    let text = verify_text(d, 2);
    assert_eq!(text.lines().count(), 11);
    assert_eq!(
        text.lines().last(),
        Some("2 more. Use --details to see all diagnostics.")
    );
    assert_eq!(r["diagnostics"][0]["ruleId"], "FAIL");
    assert_eq!(r["diagnostics"][0]["variants"], json!(["A", "B"]));
    assert_eq!(
        r["diagnostics"][0]["message"]
            .as_str()
            .unwrap()
            .chars()
            .count(),
        201
    );
    assert_eq!(
        run(d, &["verify", "--all", "--details"], 2)["diagnostics"]
            .as_array()
            .unwrap()
            .len(),
        24
    );
}

#[test]
#[cfg_attr(not(feature = "licensed"), ignore = "Requires a test module license")]
fn multiline_rule_messages_stay_on_one_line() {
    let tmp = fixture();
    let d = tmp.path();
    write(
        &d.join(RULES),
        &json!([{"id":"MSG","pointer":"","assert":"false","message":"检查\n配置\r值"}]),
    );
    let text = verify_text(d, 2);
    assert_eq!(text.trim_end(), "[A,B] /Pulse - 检查 配置 值");
}

#[test]
#[cfg_attr(not(feature = "licensed"), ignore = "Requires a test module license")]
fn compact_keeps_module_specific_rule_messages() {
    let tmp = fixture();
    let d = tmp.path();
    write(
        &d.join(RULES),
        &json!([{"id":"VALUE_RANGE","pointer":"/Channel/*/Id","assert":"false","message":"reserved ID"}]),
    );
    let result = run(d, &["verify", "--variant", "A"], 2);
    assert_eq!(result["diagnostics"][0]["message"], "reserved ID");
    assert_eq!(result["diagnostics"][0]["ruleId"], "VALUE_RANGE");
}

#[test]
#[cfg_attr(not(feature = "licensed"), ignore = "Requires a test module license")]
fn bad_rules_fail_closed() {
    let tmp = fixture();
    let d = tmp.path();
    for rule in [
        json!({"id":"X","pointer":"/Missing","assert":"true","message":"x"}),
        json!({"id":"X","pointer":"","assert":"value ==","message":"x"}),
        json!({"id":"X","pointer":"","severity":"fatal","assert":"true","message":"x"}),
        json!({"id":"X","pointer":"","asert":"true","message":"x"}),
        json!({"id":"X","pointer":"","message":"x"}),
    ] {
        write(&d.join(RULES), &json!([rule]));
        run(d, &["verify", "--all"], 3);
    }
    for expr in ["1", "current.Typo + 1 > 0", "missingFunction(value)"] {
        write(
            &d.join(RULES),
            &json!([{"id":"X","pointer":"","assert":expr,"message":"x"}]),
        );
        let result = run(d, &["generate", "--variant", "B", "--out", "bad"], 2);
        assert_eq!(result["diagnostics"][0]["ruleId"], "RULE_EXECUTION");
        assert!(!d.join("bad").exists());
    }
}

fn manifest_package(d: &Path, result: &Value) -> Value {
    let m: Value =
        serde_json::from_slice(&fs::read(d.join(result["manifest"].as_str().unwrap())).unwrap())
            .unwrap();
    m["packages"]["Pulse"].clone()
}

#[test]
#[cfg_attr(not(feature = "licensed"), ignore = "Requires a test module license")]
fn locks_include_rules_and_rule_edits_change_output_identity() {
    let tmp = fixture();
    let d = tmp.path();
    let args = ["generate", "--variant", "A", "--out", "out"];
    let first = run(d, &args, 0);
    let sha = manifest_package(d, &first)["sha256"].clone();
    write(
        &d.join(RULES),
        &json!([{"id":"OK","pointer":"","assert":"value.Channel|length > 0","message":"missing channel"}]),
    );
    let next = run(d, &args, 0);
    assert_ne!(first["manifest"], next["manifest"]);
    let path = d.join("AutoBsw.abp");
    let original = fs::read(&path).unwrap();
    let mut v: Value = serde_json::from_slice(&original).unwrap();
    v["modules"]["Pulse"]["sha256"] = sha;
    write(&path, &v);
    assert!(run(d, &args, 3)
        .to_string()
        .contains("module lock mismatch"));
    write(&d.join(RULES), &json!([]));
    assert_eq!(
        manifest_package(d, &run(d, &args, 0))["sha256"],
        v["modules"]["Pulse"]["sha256"]
    );
    fs::write(&path, original).unwrap();
    assert_eq!(first["manifest"], run(d, &args, 0)["manifest"]);
}

const SCRIPT: &str = "validation/channel.rhai";

fn install_script(d: &Path, source: &str, with_json: bool) -> std::path::PathBuf {
    let pkg = d.join("modules/PULSE_1.0.0");
    let path = pkg.join("module.json");
    let mut spec: Value = serde_json::from_slice(&fs::read(&path).unwrap()).unwrap();
    if !with_json {
        spec.as_object_mut().unwrap().remove("rules");
    }
    spec["scripts"] = json!([SCRIPT]);
    write(&path, &spec);
    fs::create_dir_all(pkg.join("validation")).unwrap();
    fs::write(pkg.join(SCRIPT), source).unwrap();
    pkg.join(SCRIPT)
}

#[test]
#[cfg_attr(not(feature = "licensed"), ignore = "Requires a test module license")]
fn scripts_and_json_report_together_on_projected_rows() {
    let tmp = fixture();
    let d = tmp.path();
    install_script(
        d,
        r#"
        fn same(a,b) { a.Id == b.Id }
        fn validate(ctx) {
            let rows = ctx.current.Channel;
            let issues = [];
            if ctx.variant == "B" && same(rows[0],rows[1]) {
                issues.push(#{ruleId:"PAIR", pointer:"/Channel/1/Id",
                    related:["/Channel/0/Id"], message:ctx["module"] + " duplicate"});
            }
            issues
        }
    "#,
        true,
    );
    write(
        &d.join(RULES),
        &json!([{"id":"SIZE","severity":"warning","pointer":"/Channel","assert":"value|length == 3","message":"count"}]),
    );
    let out = run(d, &["generate", "--variant", "B", "--out", "bad"], 2);
    assert!(!d.join("bad").exists());
    let report = out["diagnostics"].as_array().unwrap();
    assert_eq!(report.len(), 2);
    assert_eq!(report[0]["ruleFile"], "rules.json");
    assert_eq!(report[1]["ruleFile"], SCRIPT);
    assert_eq!(report[1]["ruleId"], "PAIR");
    assert_eq!(report[1]["pointer"], "/Channel/2/Id");
    assert_eq!(report[1]["related"], json!(["/Channel/1/Id"]));
    assert_eq!(report[1]["message"], "Pulse duplicate");
    assert_eq!(run(d, &["verify", "--variant", "A"], 0), json!({"ok":true}));
}

#[test]
#[cfg_attr(not(feature = "licensed"), ignore = "Requires a test module license")]
fn scripts_only_reload_and_lock() {
    let tmp = fixture();
    let d = tmp.path();
    let original = "fn validate(ctx) { [] }";
    let script = install_script(d, original, false);
    let args = ["generate", "--variant", "A", "--out", "out"];
    let before = run(d, &args, 0);
    let package = manifest_package(d, &before);
    assert!(package["rulesSha256"].is_string());
    let sha = package["sha256"].clone();
    fs::write(
        &script,
        r#"fn validate(ctx){[#{ruleId:"NOTE",severity:"info",pointer:"",message:"changed"}]}"#,
    )
    .unwrap();
    let changed = run(d, &args, 0);
    assert_eq!(changed["diagnostics"][0]["ruleId"], "NOTE");
    assert_ne!(before["manifest"], changed["manifest"]);
    let path = d.join("AutoBsw.abp");
    let mut project: Value = serde_json::from_slice(&fs::read(&path).unwrap()).unwrap();
    project["modules"]["Pulse"]["sha256"] = sha;
    write(&path, &project);
    assert!(run(d, &args, 3)
        .to_string()
        .contains("module lock mismatch"));
    fs::write(script, original).unwrap();
    run(d, &args, 0);
}

#[test]
#[cfg_attr(not(feature = "licensed"), ignore = "Requires a test module license")]
fn invalid_or_failing_scripts_block_generation() {
    let tmp = fixture();
    let d = tmp.path();
    let script = install_script(d, "fn validate(ctx) {", true);
    for code in [
        "fn validate(ctx) {",
        "fn validate() { [] }",
        "fn validate(ctx) { eval(\"1\") }",
    ] {
        fs::write(&script, code).unwrap();
        assert!(run(d, &["verify", "--all"], 3).to_string().contains(SCRIPT));
    }
    for body in [
        "throw \"error\"",
        "ctx.current.Typo",
        "42",
        "loop {}",
        r#"[#{ruleId:"ERR",message:"bad path",pointer:"/missing"}]"#,
        r#"[#{ruleId:"ERR",message:"bad severity",severity:"fatal",pointer:""}]"#,
    ] {
        fs::write(&script, format!("fn validate(ctx) {{ {body} }}")).unwrap();
        let result = run(d, &["generate", "--variant", "B", "--out", "bad"], 2);
        assert_eq!(result["diagnostics"][0]["ruleId"], "SCRIPT_EXECUTION");
        assert_eq!(result["diagnostics"][0]["ruleFile"], SCRIPT);
        assert!(!d.join("bad").exists());
    }
}
