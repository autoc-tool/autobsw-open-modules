use std::{
    env,
    path::{Path, PathBuf},
    process::Command,
};

pub fn modules_dir() -> PathBuf {
    let dir = env::var_os("AUTOBSW_MODULES")
        .map(PathBuf::from)
        .unwrap_or_else(|| Path::new(env!("CARGO_MANIFEST_DIR")).join("modules"));
    assert!(
        dir.is_absolute(),
        "AUTOBSW_MODULES must be an absolute path"
    );
    dir
}

pub fn command(dir: &Path) -> Command {
    let exe = PathBuf::from(
        env::var_os("AUTOBSW_EXE")
            .expect("Set AUTOBSW_EXE to the absolute path of the AutoBsw CLI"),
    );
    assert!(
        exe.is_absolute() && exe.is_file(),
        "AUTOBSW_EXE must point to an existing executable by absolute path: {}",
        exe.display()
    );
    let mut cli = Command::new(exe);
    cli.current_dir(dir).env("AUTOBSW_MODULES", modules_dir());
    if !cfg!(feature = "licensed") {
        // Do not let a developer's own credentials mask a public package regression.
        cli.env_remove("AUTOBSW_LICENSE")
            .env("AUTOBSW_HOME", dir.join(".autobsw"));
    }
    cli
}
