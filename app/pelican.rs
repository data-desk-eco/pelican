// The same executable handles terminal commands and menu bar actions.
use std::{
    env,
    os::unix::process::CommandExt,
    path::PathBuf,
    process::{exit, Command},
};

fn main() {
    let args: Vec<_> = env::args_os().skip(1).collect();
    let here = env::current_exe().unwrap().canonicalize().unwrap();
    let script = here.parent().unwrap().join("../Resources/run.py");
    let mut cmd = match args.first().and_then(|v| v.to_str()) {
        Some("serve") if args.len() == 2 => {
            let pack = PathBuf::from(&args[1]);
            if !pack.join("trunk-stq.safetensors").is_file() {
                eprintln!("Choose the merged Pelican model directory.");
                exit(2);
            }
            let mut c = Command::new(env::var_os("SUSHI").unwrap_or_else(|| "sushi".into()));
            c.arg("serve").arg("--model").arg(pack).args([
                "--port",
                "9964",
                "--ctx-size",
                "65536",
                "--no-mtp",
                "--kv-quant",
                "8",
                "--qwen-gdn",
                "16",
                "--max-concurrent",
                "1",
                "--vision-bf16",
                "--ban-script",
                "off",
                "--prefix-cache-disk",
                "off",
                "--prefix-cache-mem",
                "1GB",
            ]);
            c
        }
        Some("draw" | "batch") if args.len() == 3 => {
            if !PathBuf::from(&args[1]).is_file() {
                eprintln!("Input file missing.");
                exit(2);
            }
            if args[0] == "batch" && PathBuf::from(&args[2]).exists() {
                eprintln!("Choose a new Parquet file.");
                exit(2);
            }
            let mut c = Command::new("uv");
            c.arg("run").arg("--script").arg(script).args(&args);
            c
        }
        _ => {
            println!("Pelican\n  pelican serve PACK\n  pelican draw IMAGE KIND\n  pelican batch SITES.csv OUTPUT.parquet");
            exit(if args.is_empty() || args[0] == "--help" {
                0
            } else {
                2
            })
        }
    };
    cmd.env("PYTHONDONTWRITEBYTECODE", "1");
    eprintln!("Could not start runner: {}", cmd.exec());
    exit(1)
}
