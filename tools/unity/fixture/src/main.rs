//! Exercise the five open module templates with the fixed Unity test vector.
//! There is no project loader, credential handling or release signing here.
use minijinja::{Environment, UndefinedBehavior};
use rhai::{serde::to_dynamic, Array, Engine, Scope};
use serde_json::{json, Value};
use std::{error::Error, io};

fn main() -> Result<(), Box<dyn Error>> {
    let test: Value = serde_json::from_reader(io::stdin())?;
    let mut vector: Value = serde_json::from_str(include_str!("../input.json"))?;
    let board = test["board"].as_str().ok_or("missing board")?;
    vector["platform"] = json!(board);
    vector["configurationVariant"] = json!("preCompile");
    vector["configurationSets"] = json!([]);
    vector["compatibility"] = vector["canCompatibility"][board].clone();
    let cases = test["cases"].as_object().ok_or("missing cases")?;
    assert_eq!(
        cases.keys().collect::<Vec<_>>(),
        vector["effective"]
            .as_object()
            .unwrap()
            .keys()
            .collect::<Vec<_>>()
    );
    let mut templates = Environment::new();
    templates.set_undefined_behavior(UndefinedBehavior::Strict);
    templates.set_keep_trailing_newline(true);
    templates.set_fuel(Some(2_000_000));
    templates.add_function("hex32", |number: u32| format!("{number:#010X}"));
    let mut rhai = Engine::new();
    rhai.set_max_expr_depths(128, 128);
    rhai.set_max_operations(500_000);
    let mut outputs = json!({});
    vector["derived"] = json!({});
    for (name, case) in cases {
        vector["instances"][name]["capabilities"] = case["capabilities"].clone();
        vector["instances"][name]["version"] = case["version"].clone();
    }
    for (name, case) in cases {
        eprintln!("Testing {name} on {board}");
        let mut data = vector.clone();
        data["current"] = vector["effective"][name].clone();
        data["instance"] = json!(name);
        data["module"] = json!(name);
        data["version"] = case["version"].clone();
        // Compile all rule expressions, including those not selected by this fixture.
        for rule in case["rules"].as_array().unwrap() {
            for property in ["when", "assert"] {
                if let Some(expr) = rule[property].as_str() {
                    let _ = templates.compile_expression(expr)?;
                }
            }
        }
        for script in case["scripts"].as_array().unwrap() {
            let ast = rhai.compile(script.as_str().unwrap())?;
            let findings =
                rhai.call_fn::<Array>(&mut Scope::new(), &ast, "validate", (to_dynamic(&data)?,))?;
            assert!(
                findings.is_empty(),
                "{name} rejected the test vector: {findings:?}"
            );
        }
        if let Some(template) = case["derive"].as_str() {
            let derived: Value = serde_json::from_str(&templates.render_str(template, &data)?)?;
            vector["derived"][name] = derived["derived"].clone();
            data["derived"] = vector["derived"].clone();
            for (k, v) in derived["derived"]
                .as_object()
                .ok_or("expected derived fields")?
            {
                data[k] = v.clone();
            }
        }
        for (path, text) in case["templates"].as_object().unwrap() {
            let compiled = templates.template_from_str(text.as_str().unwrap())?;
            if !path.ends_with(".bin") {
                assert!(outputs.get(path).is_none(), "duplicate output: {path}");
                outputs[path] = json!(compiled.render(&data)?);
            }
        }
    }
    serde_json::to_writer(io::stdout(), &outputs)?;
    Ok(())
}
