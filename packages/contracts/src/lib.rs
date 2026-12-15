use serde::{Deserialize, Serialize};
use std::io::{self, Read, Write};
use subtle::ConstantTimeEq;

pub const VERSION: u32 = 1;
pub const MAX_FRAME: usize = 65_536;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    version: u32,
    token: String,
    id: String,
    kind: String,
    payload: Payload,
}

#[derive(Deserialize)]
#[serde(untagged, deny_unknown_fields)]
enum Payload {
    Hello { versions: Vec<u64> },
    Empty {},
}

#[derive(Serialize)]
pub struct Reply {
    pub version: u32,
    pub id: String,
    pub kind: &'static str,
}

pub struct Session {
    token: String,
    negotiated: bool,
}

fn is_hex(value: &str, size: usize) -> bool {
    value.len() == size
        && value
            .bytes()
            .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
}

impl Session {
    pub fn new(token: &str) -> Result<Self, &'static str> {
        if !is_hex(token, 64) {
            return Err("invalid session token");
        }
        Ok(Self {
            token: token.to_owned(),
            negotiated: false,
        })
    }

    pub fn handle(&mut self, bytes: &[u8]) -> Result<Reply, &'static str> {
        if bytes.len() > MAX_FRAME {
            return Err("frame too large");
        }
        let request: Request = serde_json::from_slice(bytes).map_err(|_| "invalid request")?;
        if !bool::from(self.token.as_bytes().ct_eq(request.token.as_bytes())) {
            return Err("authentication failed");
        }
        if request.version != VERSION || !is_hex(&request.id, 32) {
            return Err("invalid version or id");
        }
        let kind = match (request.kind.as_str(), request.payload) {
            ("hello", Payload::Hello { versions }) if !self.negotiated => {
                if versions.len() > 16 || !versions.contains(&u64::from(VERSION)) {
                    return Err("no supported version");
                }
                self.negotiated = true;
                "hello"
            }
            ("ping", Payload::Empty {}) if self.negotiated => "pong",
            _ => return Err("invalid session operation"),
        };
        Ok(Reply {
            version: VERSION,
            id: request.id,
            kind,
        })
    }
}

pub fn read_frame(input: &mut impl Read) -> io::Result<Option<Vec<u8>>> {
    let mut prefix = [0u8; 4];
    match input.read(&mut prefix[..1])? {
        0 => return Ok(None),
        _ => input.read_exact(&mut prefix[1..])?,
    }
    let size = u32::from_be_bytes(prefix) as usize;
    if size == 0 || size > MAX_FRAME {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "invalid frame size",
        ));
    }
    let mut frame = vec![0; size];
    input.read_exact(&mut frame)?;
    Ok(Some(frame))
}

pub fn write_frame(output: &mut impl Write, frame: &[u8]) -> io::Result<()> {
    if frame.is_empty() || frame.len() > MAX_FRAME {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "invalid frame size",
        ));
    }
    output.write_all(&(frame.len() as u32).to_be_bytes())?;
    output.write_all(frame)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn request(kind: &str, payload: serde_json::Value) -> serde_json::Value {
        serde_json::json!({"version": 1, "token": "a".repeat(64), "id": "b".repeat(32),
            "kind": kind, "payload": payload})
    }

    #[test]
    fn negotiation_and_authentication() {
        let mut session = Session::new(&"a".repeat(64)).unwrap();
        let ping = request("ping", serde_json::json!({}));
        assert!(session.handle(&serde_json::to_vec(&ping).unwrap()).is_err());
        let mut hello = request("hello", serde_json::json!({"versions": [2]}));
        assert!(session
            .handle(&serde_json::to_vec(&hello).unwrap())
            .is_err());
        hello["payload"]["versions"] = serde_json::json!([1]);
        hello["token"] = serde_json::json!("c".repeat(64));
        assert!(session
            .handle(&serde_json::to_vec(&hello).unwrap())
            .is_err());
        hello["token"] = serde_json::json!("a".repeat(64));
        assert!(session.handle(&serde_json::to_vec(&hello).unwrap()).is_ok());
        assert_eq!(
            session
                .handle(&serde_json::to_vec(&ping).unwrap())
                .unwrap()
                .kind,
            "pong"
        );
        hello["version"] = serde_json::json!(2);
        assert!(session
            .handle(&serde_json::to_vec(&hello).unwrap())
            .is_err());
        hello["version"] = serde_json::json!(1);
        hello["extra"] = serde_json::json!(true);
        assert!(session
            .handle(&serde_json::to_vec(&hello).unwrap())
            .is_err());
    }

    #[test]
    fn array_payload_is_rejected() {
        let mut session = Session::new(&"a".repeat(64)).unwrap();
        let input = format!(
            r#"{{"version":1,"token":"{}","id":"{}","kind":"hello","payload":[[1]]}}"#,
            "a".repeat(64),
            "b".repeat(32)
        );
        assert!(session.handle(input.as_bytes()).is_err());
    }

    #[test]
    fn duplicate_payload_fields_are_rejected() {
        let mut session = Session::new(&"a".repeat(64)).unwrap();
        let input = format!(
            r#"{{"version":1,"token":"{}","id":"{}","kind":"hello","payload":{{"versions":[2],"versions":[1]}}}}"#,
            "a".repeat(64),
            "b".repeat(32)
        );
        assert!(session.handle(input.as_bytes()).is_err());
    }

    #[test]
    fn framing_rejects_invalid_and_truncated_input() {
        assert!(read_frame(&mut &b""[..]).unwrap().is_none());
        assert!(read_frame(&mut &b"\0\0\0\0"[..]).is_err());
        assert!(read_frame(&mut &b"\0\x01\0\x01"[..]).is_err());
        assert!(read_frame(&mut &b"\0\0\0\x02a"[..]).is_err());
        let mut bytes = Vec::new();
        write_frame(&mut bytes, b"hello").unwrap();
        assert_eq!(
            read_frame(&mut bytes.as_slice()).unwrap().unwrap(),
            b"hello"
        );
    }
}
