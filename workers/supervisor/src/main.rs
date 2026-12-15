use chehra_contracts::{read_frame, write_frame, Session};
use std::io::{self, Write};

fn run() -> Result<(), Box<dyn std::error::Error>> {
    let token = std::env::var("CHEHRA_SESSION_TOKEN")?;
    let mut session = Session::new(&token)?;
    std::env::remove_var("CHEHRA_SESSION_TOKEN");
    let mut input = io::stdin().lock();
    let mut output = io::stdout().lock();
    while let Some(frame) = read_frame(&mut input)? {
        let reply = session.handle(&frame)?;
        write_frame(&mut output, &serde_json::to_vec(&reply)?)?;
        output.flush()?;
        eprintln!("{{\"event\":\"ipc_request_completed\"}}");
    }
    Ok(())
}

fn main() {
    if run().is_err() {
        eprintln!("{{\"event\":\"ipc_session_rejected\"}}");
        std::process::exit(1);
    }
}
