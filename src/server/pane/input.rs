//! Bytes for the pane's program, written on a thread of its own.
//!
//! A program that stops reading fills the PTY's input queue and the write
//! blocks until it reads again. The core loop must not wait for that, or every
//! pane and client stalls behind one program.

use std::io::{self, Write};
use std::sync::mpsc::{self, Sender};
use std::thread;

pub struct PtyInput {
    queue: Sender<Vec<u8>>,
}

impl PtyInput {
    pub fn spawn(mut writer: Box<dyn Write + Send>) -> Self {
        let (queue, pending) = mpsc::channel::<Vec<u8>>();
        thread::spawn(move || {
            for bytes in pending {
                if writer
                    .write_all(&bytes)
                    .and_then(|()| writer.flush())
                    .is_err()
                {
                    break;
                }
            }
        });
        Self { queue }
    }

    /// Queue bytes in order. Fails only once the PTY no longer takes input.
    pub fn send(&self, bytes: &[u8]) -> io::Result<()> {
        if bytes.is_empty() {
            return Ok(());
        }
        self.queue
            .send(bytes.to_vec())
            .map_err(|_| io::Error::from(io::ErrorKind::BrokenPipe))
    }
}
