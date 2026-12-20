// Isolated Cargo experiment. Only the kernel crate uses the GPU backend.
use std::env;
use std::path::PathBuf;
use std::process::Command;

fn main() {
    let obj = PathBuf::from(env::var_os("OUT_DIR").unwrap()).join("kernel.o");
    println!("cargo:rerun-if-changed=kernel.rs");
    for key in ["KERNEL_RUSTC", "KERNEL_WORKER"] {
        println!("cargo:rerun-if-env-changed={key}");
        println!("cargo:rerun-if-changed={}", env::var(key).unwrap());
    }
    let result = Command::new(env::var_os("KERNEL_RUSTC").unwrap())
        .env("RUSTC_GPU_BACKEND", env::var_os("KERNEL_WORKER").unwrap())
        .args(["--edition=2021", "--crate-type=lib", "--emit=obj", "-Cpanic=abort",
               "-Coverflow-checks=no", "-Cdebuginfo=0", "-Zvalidate-mir=no", "kernel.rs", "-o"])
        .arg(&obj)
        .output().unwrap();
    eprint!("{}", String::from_utf8_lossy(&result.stderr));
    assert!(result.status.success());
    assert!(String::from_utf8_lossy(&result.stderr).contains("GPU upload="));
    println!("cargo:rustc-link-arg={}", obj.display());
}
