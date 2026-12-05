use std::io::Write;
use std::process::ExitCode;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};

use matrixctl::cli::{Deps, run};

fn main() -> ExitCode {
    let stop = Arc::new(AtomicBool::new(false));
    let flag = Arc::clone(&stop);
    if ctrlc::set_handler(move || flag.store(true, Ordering::SeqCst)).is_err() {
        eprintln!("warning: Ctrl-C will not stop `log follow` cleanly");
    }
    let mut deps = Deps::real();
    deps.keep_going = Box::new(move || !stop.load(Ordering::SeqCst));
    let stdout = std::io::stdout();
    let stderr = std::io::stderr();
    let code = run(
        std::env::args(),
        &deps,
        &mut stdout.lock(),
        &mut stderr.lock(),
    );
    let _ = std::io::stdout().flush();
    ExitCode::from(code)
}
