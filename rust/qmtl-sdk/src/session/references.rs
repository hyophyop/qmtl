//! Host-local, write-once request references. A lookup still requires a current grant.
use super::{Failure, Id, LIMIT, Result, Value, decode_message};
use sha2::{Digest, Sha256};
use std::path::Path;

pub(super) fn generate() -> Result<Id> {
    let mut bytes = [0; 16];
    getrandom::fill(&mut bytes).map_err(|_| unavailable(true))?;
    Ok(Id(hex(&bytes)))
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

pub(super) fn digest(value: &Value) -> Result<&str> {
    value
        .as_str()
        .filter(|s| s.len() == 64 && s.bytes().all(|b| matches!(b,b'0'..=b'9'|b'a'..=b'f')))
        .ok_or_else(Failure::broken)
}

pub(super) fn identity(scope: &str, record: &Value) -> String {
    let plan = &record["plan"];
    crate::forecast::digest(&serde_json::json!([scope, {
        "world":"paper","action":plan["kind"],"plan":plan,"binding":record["binding"]
    }]))
}

fn unavailable(automatic: bool) -> Failure {
    Failure::at(
        "reference",
        if automatic {
            "request_id_required"
        } else {
            "reference_unavailable"
        },
        "Preserve an explicit request ID and restore the private reference directory.",
    )
}

fn corrupt() -> Failure {
    Failure::at(
        "reference",
        "recovery_required",
        "Recover the original private reference and use lookup.",
    )
}

#[cfg(unix)]
mod store {
    use super::*;
    use rustix::fs::OFlags;
    use std::fs::{self, File, OpenOptions};
    use std::io::{ErrorKind, Read, Write};
    use std::os::unix::fs::{DirBuilderExt, MetadataExt, OpenOptionsExt};
    use std::path::PathBuf;

    fn private(meta: &fs::Metadata) -> bool {
        meta.mode() & 0o077 == 0 && meta.uid() == rustix::process::getuid().as_raw()
    }
    fn sync(path: &Path) -> std::io::Result<()> {
        OpenOptions::new()
            .read(true)
            .custom_flags((OFlags::DIRECTORY | OFlags::NOFOLLOW).bits() as i32)
            .open(path)?
            .sync_all()
    }
    fn folder(root: &Path, scope: &str, create: bool) -> std::io::Result<Option<PathBuf>> {
        let path = root.join(format!(".qmtl-requests-{scope}"));
        if create {
            match fs::DirBuilder::new().mode(0o700).create(&path) {
                Err(e) if e.kind() == ErrorKind::AlreadyExists => (),
                result => result?,
            }
        }
        match path.symlink_metadata() {
            Ok(m) if m.is_dir() && private(&m) => {
                if create {
                    sync(root)?
                }
                Ok(Some(path))
            }
            Err(e) if !create && e.kind() == ErrorKind::NotFound => Ok(None),
            _ => Err(ErrorKind::PermissionDenied.into()),
        }
    }

    fn filename(id: &Id) -> String {
        format!("{}.qref", hex(id.as_str().as_bytes()))
    }

    fn load(path: &Path, project: &str, scope: &str) -> Result<(Id, String)> {
        let file = OpenOptions::new()
            .read(true)
            .custom_flags((OFlags::NOFOLLOW | OFlags::NONBLOCK).bits() as i32)
            .open(path)
            .map_err(|_| corrupt())?;
        let meta = file.metadata().map_err(|_| corrupt())?;
        if !meta.is_file() || !private(&meta) || meta.len() > LIMIT + 65 {
            return Err(corrupt());
        }
        let mut raw = Vec::new();
        file.take(LIMIT + 66)
            .read_to_end(&mut raw)
            .map_err(|_| corrupt())?;
        let (seal, body) = raw.split_at_checked(65).ok_or_else(corrupt)?;
        if seal != format!("{:x}\n", Sha256::digest(body)).as_bytes() {
            return Err(corrupt());
        }
        let row = decode_message(body).map_err(|_| corrupt())?;
        let id =
            Id::parse(row["request_id"].as_str().ok_or_else(corrupt)?).map_err(|_| corrupt())?;
        if row.as_object().map(|m| m.len()) != Some(12)
            || row["schema"] != 1
            || row["project"] != project
            || row["world"] != "paper"
            || row["scope"] != scope
            || !row["dag"].is_object()
            || !row["binding"].is_object()
            || !row["plan"].is_object()
            || !row["plan"]["kind"].is_string()
            || row["plan"]["kind"] != row["dag"]["kind"]
            || row["read_version"].as_u64().is_none_or(|n| n == 0)
            || !row["build"].as_str().is_some_and(super::super::identifier)
            || row["identity"] != identity(scope, &row)
            || path.file_name().and_then(|s| s.to_str()) != Some(filename(&id).as_str())
            || digest(&row["confirmation"]).is_err()
        {
            return Err(corrupt());
        }
        Ok((id, row["identity"].as_str().ok_or_else(corrupt)?.to_owned()))
    }

    pub(crate) fn requests(root: &Path, project: &str, scope: &str) -> Result<Vec<Id>> {
        let Some(dir) = folder(root, scope, false).map_err(|_| corrupt())? else {
            return Ok(Vec::new());
        };
        let mut result = Vec::new();
        for entry in fs::read_dir(dir).map_err(|_| corrupt())? {
            let path = entry.map_err(|_| corrupt())?.path();
            if path.extension().is_some_and(|x| x == "qref") {
                result.push(load(&path, project, scope)?.0)
            }
        }
        result.sort_by(|a, b| a.as_str().cmp(b.as_str()));
        Ok(result)
    }

    fn publish(temp: &Path, target: &Path, body: &[u8], file: &mut File) -> std::io::Result<()> {
        writeln!(file, "{:x}", Sha256::digest(body))?;
        file.write_all(body)?;
        file.sync_all()?;
        fs::hard_link(temp, target)
    }

    pub(crate) fn keep(root: &Path, row: &Value, automatic: bool) -> Result<()> {
        let failed = |_| unavailable(automatic);
        let scope = digest(&row["scope"])?;
        let project = row["project"].as_str().ok_or_else(Failure::broken)?;
        let id = Id::parse(row["request_id"].as_str().ok_or_else(Failure::broken)?)?;
        let body = serde_json::to_vec(row).map_err(|_| Failure::invalid())?;
        if body.len() as u64 > LIMIT {
            return Err(unavailable(automatic));
        }
        let dir = folder(root, scope, true)
            .map_err(failed)?
            .ok_or_else(|| unavailable(automatic))?;
        let temp = dir.join(format!(".{}.partial", generate()?.as_str()));
        let target = dir.join(filename(&id));
        let mut file = OpenOptions::new()
            .create_new(true)
            .write(true)
            .mode(0o600)
            .open(&temp)
            .map_err(failed)?;
        let published = publish(&temp, &target, &body, &mut file);
        fs::remove_file(&temp).map_err(failed)?;
        match published {
            Err(e) if e.kind() == ErrorKind::AlreadyExists => {
                let (_, identity) = load(&target, project, scope)?;
                if row["identity"] != identity {
                    return Err(Failure::at(
                        "reference",
                        "request_conflict",
                        "Look up the original ID or use a new request.",
                    ));
                }
            }
            result => result.map_err(failed)?,
        }
        sync(&dir).map_err(failed)
    }
}

#[cfg(unix)]
pub(super) use store::{keep, requests};

#[cfg(not(unix))]
pub(super) fn keep(_: &Path, _: &Value, automatic: bool) -> Result<()> {
    Err(unavailable(automatic))
}

#[cfg(not(unix))]
pub(super) fn requests(_: &Path, _: &str, _: &str) -> Result<Vec<Id>> {
    Err(unavailable(false))
}
