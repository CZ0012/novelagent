//! Local-only, author-selected work folder access. No arbitrary path read command.
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    fs,
    io::Read,
    path::{Component, Path, PathBuf},
    sync::Mutex,
};
static ACCESS: Mutex<()> = Mutex::new(());
const MAX_FILE: u64 = 16 * 1024 * 1024;
const MAX_TOTAL: u64 = 64 * 1024 * 1024;
const MAX_ENTRIES: usize = 4000;
const MAX_FILES: usize = 500;
#[derive(Clone, Serialize, Deserialize)]
pub struct Identity {
    backend_url: String,
    workspace_id: String,
    project_id: String,
}
#[derive(Serialize, Deserialize)]
struct Binding {
    identity: Identity,
    folder: PathBuf,
    baseline: BTreeMap<String, String>,
    observed: BTreeMap<String, String>,
}
#[derive(Clone, Serialize, Deserialize)]
pub struct AckFile {
    relative_path: String,
    sha256: String,
}
#[derive(Serialize)]
pub struct Entry {
    relative_path: String,
    name: String,
    size: u64,
    sha256: String,
    change: String,
}
#[derive(Serialize)]
pub struct Scan {
    binding_id: String,
    folder_name: String,
    folder_path: String,
    files: Vec<Entry>,
    missing: Vec<String>,
    skipped: usize,
    limited: bool,
}
#[cfg(test)]
thread_local! {static TEST_STORAGE: std::cell::RefCell<Option<PathBuf>>=const {std::cell::RefCell::new(None)};}
fn storage_dir() -> PathBuf {
    #[cfg(test)]
    {
        if let Some(path) = TEST_STORAGE.with(|s| s.borrow().clone()) {
            return path;
        }
    }
    super::app_data_dir().join("work-folders")
}
fn digest(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}
fn identity_path(identity: &Identity) -> Result<PathBuf, String> {
    if [
        &identity.backend_url,
        &identity.workspace_id,
        &identity.project_id,
    ]
    .iter()
    .any(|s| s.is_empty() || s.len() > 2048)
    {
        return Err("Invalid work folder identity".into());
    }
    Ok(storage_dir().join(format!(
        "{}.json",
        digest(&serde_json::to_vec(identity).map_err(|_| "Invalid identity")?)
    )))
}
fn load(identity: &Identity) -> Result<Option<Binding>, String> {
    let path = identity_path(identity)?;
    match fs::read(path) {
        Ok(bytes) => serde_json::from_slice(&bytes)
            .map(Some)
            .map_err(|_| "Work folder binding is invalid".into()),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(None),
        Err(_) => Err("Cannot load work folder binding".into()),
    }
}
fn save(binding: &Binding) -> Result<(), String> {
    let path = identity_path(&binding.identity)?;
    fs::create_dir_all(path.parent().unwrap()).map_err(|_| "Cannot save work folder binding")?;
    let tmp = path.with_extension("tmp");
    fs::write(
        &tmp,
        serde_json::to_vec(binding).map_err(|_| "Cannot serialize work folder binding")?,
    )
    .map_err(|_| "Cannot save work folder binding")?;
    fs::rename(tmp, path).map_err(|_| "Cannot save work folder binding".into())
}
fn reparse(meta: &fs::Metadata) -> bool {
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        return meta.file_attributes() & 0x400 != 0;
    }
    #[cfg(not(windows))]
    {
        meta.file_type().is_symlink()
    }
}
fn supported(path: &Path) -> bool {
    matches!(
        path.extension()
            .and_then(|s| s.to_str())
            .map(str::to_ascii_lowercase)
            .as_deref(),
        Some("txt" | "md" | "markdown" | "rtf" | "docx")
    )
}
fn safe_relative(value: &str) -> bool {
    !value.is_empty()
        && Path::new(value)
            .components()
            .all(|c| matches!(c, Component::Normal(_)))
}
fn checked_path(root: &Path, relative: &str) -> Result<PathBuf, String> {
    if !safe_relative(relative) {
        return Err("Invalid relative document path".into());
    }
    let root_meta = fs::symlink_metadata(root).map_err(|_| "Work folder is unavailable")?;
    if reparse(&root_meta) || !root_meta.is_dir() {
        return Err("Linked work folders are not supported".into());
    }
    let mut current = root.to_path_buf();
    for component in Path::new(relative).components() {
        current.push(component.as_os_str());
        let meta = fs::symlink_metadata(&current).map_err(|_| "Document is unavailable")?;
        if reparse(&meta) {
            return Err("Linked documents are not supported".into());
        }
    }
    Ok(current)
}
fn bounded_read(path: &Path, root: &Path) -> Result<Vec<u8>, String> {
    let meta = fs::symlink_metadata(path).map_err(|_| "Document is unavailable")?;
    if reparse(&meta) || !meta.is_file() || meta.len() > MAX_FILE || !supported(path) {
        return Err("Document is unsupported or exceeds the size limit".into());
    }
    let mut options = fs::OpenOptions::new();
    options.read(true);
    #[cfg(windows)]
    {
        use std::os::windows::fs::OpenOptionsExt;
        options.custom_flags(0x00200000);
    }
    let file = options.open(path).map_err(|_| "Cannot read document")?;
    let opened_meta = file.metadata().map_err(|_| "Cannot inspect document")?;
    if reparse(&opened_meta) || !opened_meta.is_file() {
        return Err("Linked documents are not supported".into());
    }
    // Resolve the opened handle, not merely its name, to close junction-swap escape races.
    #[cfg(windows)]
    {
        use std::os::windows::{ffi::OsStringExt, io::AsRawHandle};
        #[link(name = "kernel32")]
        extern "system" {
            fn GetFinalPathNameByHandleW(
                handle: *mut std::ffi::c_void,
                path: *mut u16,
                size: u32,
                flags: u32,
            ) -> u32;
        }
        let mut buffer = vec![0u16; 32768];
        let length = unsafe {
            GetFinalPathNameByHandleW(
                file.as_raw_handle(),
                buffer.as_mut_ptr(),
                buffer.len() as u32,
                0,
            )
        };
        if length == 0 || length as usize >= buffer.len() {
            return Err("Cannot verify document location".into());
        }
        let actual = PathBuf::from(std::ffi::OsString::from_wide(&buffer[..length as usize]));
        if !actual.starts_with(root) {
            return Err("Document is outside the selected work folder".into());
        }
    }
    #[cfg(not(windows))]
    {
        if !path
            .canonicalize()
            .map_err(|_| "Cannot verify document location")?
            .starts_with(root)
        {
            return Err("Document is outside the selected work folder".into());
        }
    }
    let mut bytes = Vec::new();
    file.take(MAX_FILE + 1)
        .read_to_end(&mut bytes)
        .map_err(|_| "Cannot read document")?;
    if bytes.len() as u64 > MAX_FILE {
        return Err("Document exceeds the size limit".into());
    }
    Ok(bytes)
}
fn binding_id(binding: &Binding) -> String {
    digest(
        format!(
            "{}\n{}\n{}",
            binding.identity.backend_url,
            binding.identity.workspace_id,
            binding.folder.display()
        )
        .as_bytes(),
    )
}
fn scan(binding: &mut Binding) -> Result<Scan, String> {
    let meta =
        fs::symlink_metadata(&binding.folder).map_err(|_| "Selected work folder is unavailable")?;
    if reparse(&meta) || !meta.is_dir() {
        return Err("Selected work folder is unavailable or linked".into());
    }
    let mut result = Scan {
        binding_id: binding_id(binding),
        folder_name: binding
            .folder
            .file_name()
            .unwrap_or_default()
            .to_string_lossy()
            .into(),
        folder_path: binding.folder.to_string_lossy().into(),
        files: vec![],
        missing: vec![],
        skipped: 0,
        limited: false,
    };
    let mut queue = vec![(binding.folder.clone(), 0)];
    let mut count = 0;
    let mut total = 0;
    binding.observed.clear();
    'walk: while let Some((dir, depth)) = queue.pop() {
        let entries = match fs::read_dir(dir) {
            Ok(e) => e,
            Err(_) => {
                result.skipped += 1;
                result.limited = true;
                continue;
            }
        };
        for entry in entries {
            count += 1;
            if count > MAX_ENTRIES {
                result.limited = true;
                break 'walk;
            }
            let entry = match entry {
                Ok(e) => e,
                Err(_) => {
                    result.skipped += 1;
                    result.limited = true;
                    continue;
                }
            };
            let path = entry.path();
            let name = entry.file_name().to_string_lossy().into_owned();
            if name.starts_with('.')
                || name.starts_with('~')
                || name.ends_with('~')
                || matches!(
                    name.to_ascii_lowercase().as_str(),
                    "node_modules" | "target" | "__pycache__"
                )
            {
                result.skipped += 1;
                continue;
            }
            let meta = match fs::symlink_metadata(&path) {
                Ok(m) => m,
                Err(_) => {
                    result.skipped += 1;
                    result.limited = true;
                    continue;
                }
            };
            if reparse(&meta) {
                result.skipped += 1;
                continue;
            }
            if meta.is_dir() {
                if depth < 12 {
                    queue.push((path, depth + 1));
                } else {
                    result.skipped += 1;
                    result.limited = true;
                }
                continue;
            }
            if !meta.is_file() || !supported(&path) || meta.len() > MAX_FILE {
                result.skipped += 1;
                continue;
            }
            if result.files.len() >= MAX_FILES || total + meta.len() > MAX_TOTAL {
                result.limited = true;
                break 'walk;
            }
            let bytes = match bounded_read(&path, &binding.folder) {
                Ok(b) => b,
                Err(_) => {
                    result.skipped += 1;
                    result.limited = true;
                    continue;
                }
            };
            total += bytes.len() as u64;
            let relative = path
                .strip_prefix(&binding.folder)
                .unwrap()
                .to_string_lossy()
                .replace('\\', "/");
            let sha = digest(&bytes);
            let change = match binding.baseline.get(&relative) {
                None => "added",
                Some(old) if old == &sha => "unchanged",
                _ => "modified",
            };
            binding.observed.insert(relative.clone(), sha.clone());
            result.files.push(Entry {
                relative_path: relative,
                name,
                size: bytes.len() as u64,
                sha256: sha,
                change: change.into(),
            });
        }
    }
    // An incomplete traversal cannot establish absence.
    if !result.limited {
        result.missing = binding
            .baseline
            .keys()
            .filter(|p| !binding.observed.contains_key(*p) && matches!(fs::symlink_metadata(binding.folder.join(p)),Err(e) if e.kind()==std::io::ErrorKind::NotFound))
            .cloned()
            .collect();
    }
    result
        .files
        .sort_by(|a, b| a.relative_path.cmp(&b.relative_path));
    Ok(result)
}
#[tauri::command]
pub async fn work_folder_scan(identity: Identity) -> Result<Option<Scan>, String> {
    tauri::async_runtime::spawn_blocking(move || scan_saved(identity))
        .await
        .map_err(|_| "Folder scan failed".to_string())?
}
fn scan_saved(identity: Identity) -> Result<Option<Scan>, String> {
    let _guard = ACCESS.lock().map_err(|_| "Work folder is busy")?;
    let Some(mut binding) = load(&identity)? else {
        return Ok(None);
    };
    let result = scan(&mut binding)?;
    save(&binding)?;
    Ok(Some(result))
}
#[tauri::command]
pub async fn work_folder_read(
    identity: Identity,
    binding_id: String,
    relative_path: String,
    sha256: String,
) -> Result<tauri::ipc::Response, String> {
    tauri::async_runtime::spawn_blocking(move || {
        read_saved(identity, binding_id, relative_path, sha256).map(tauri::ipc::Response::new)
    })
    .await
    .map_err(|_| "Document read failed".to_string())?
}
fn read_saved(
    identity: Identity,
    expected_binding_id: String,
    relative_path: String,
    sha256: String,
) -> Result<Vec<u8>, String> {
    let _guard = ACCESS.lock().map_err(|_| "Work folder is busy")?;
    let binding = load(&identity)?.ok_or("No work folder selected")?;
    if binding_id(&binding) != expected_binding_id {
        return Err("Work folder selection changed".into());
    }
    if binding.observed.get(&relative_path) != Some(&sha256) {
        return Err("Document was not selected from the current scan".into());
    }
    let path = checked_path(&binding.folder, &relative_path)?;
    let bytes = bounded_read(&path, &binding.folder)?;
    if digest(&bytes) != sha256 {
        return Err("Document changed; scan the folder again".into());
    }
    Ok(bytes)
}
#[tauri::command]
pub fn work_folder_acknowledge(
    identity: Identity,
    binding_id: String,
    files: Vec<AckFile>,
) -> Result<(), String> {
    let _guard = ACCESS.lock().map_err(|_| "Work folder is busy")?;
    let mut binding = load(&identity)?.ok_or("No work folder selected")?;
    if self::binding_id(&binding) != binding_id {
        return Err("Work folder selection changed".into());
    }
    if files.len() > MAX_FILES {
        return Err("Too many acknowledgements".into());
    }
    for file in &files {
        if binding.observed.get(&file.relative_path) != Some(&file.sha256) {
            return Err("Acknowledgement does not match the scanned document".into());
        }
    }
    for file in files {
        binding.baseline.insert(file.relative_path, file.sha256);
    }
    save(&binding)
}
#[tauri::command]
pub fn work_folder_rebind(
    identity: Identity,
    target_identity: Identity,
    expected_binding_id: String,
) -> Result<(), String> {
    let _guard = ACCESS.lock().map_err(|_| "Work folder is busy")?;
    if identity.project_id != "__onboarding__"
        || identity.backend_url != target_identity.backend_url
        || identity.workspace_id != target_identity.workspace_id
        || target_identity.project_id == "__onboarding__"
    {
        return Err("Only onboarding bindings can move to a project in the same workspace".into());
    }
    let mut binding = load(&identity)?.ok_or("No work folder selected")?;
    if binding_id(&binding) != expected_binding_id {
        return Err("Work folder selection changed".into());
    }
    if let Some(existing) = load(&target_identity)? {
        if existing.folder != binding.folder {
            return Err("Target project already has another work folder".into());
        }
        binding.baseline = existing.baseline;
    } else {
        binding.baseline.clear();
    }
    binding.identity = target_identity;
    save(&binding)
}
#[tauri::command]
pub async fn work_folder_select(identity: Identity) -> Result<Option<Scan>, String> {
    tauri::async_runtime::spawn_blocking(move || select(identity))
        .await
        .map_err(|_| "Folder picker failed".to_string())?
}
fn select(identity: Identity) -> Result<Option<Scan>, String> {
    identity_path(&identity)?;
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        let output=std::process::Command::new("powershell.exe").args(["-NoProfile","-STA","-NonInteractive","-Command", "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); Add-Type -AssemblyName System.Windows.Forms; $d = New-Object System.Windows.Forms.FolderBrowserDialog; $d.Description = '选择小说工作文件夹 / Select work folder'; $d.ShowNewFolderButton = $false; if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { [Console]::Write($d.SelectedPath) }; $d.Dispose()"] ).creation_flags(0x08000000).output().map_err(|_|"Cannot open native folder picker")?;
        if !output.status.success() {
            return Err("Native folder picker failed".into());
        }
        let selected = String::from_utf8(output.stdout).map_err(|_| "Invalid folder selection")?;
        if selected.is_empty() {
            return Ok(None);
        }
        return finalize_selection(identity, PathBuf::from(selected));
    }
    #[cfg(not(windows))]
    {
        Err("Native work folder selection is currently available on Windows".into())
    }
}
fn finalize_selection(identity: Identity, selected: PathBuf) -> Result<Option<Scan>, String> {
    let _guard = ACCESS.lock().map_err(|_| "Work folder is busy")?;
    let folder = selected;
    let meta = fs::symlink_metadata(&folder).map_err(|_| "Selected folder is unavailable")?;
    if reparse(&meta) || !meta.is_dir() {
        return Err("Linked folders are not supported".into());
    }
    let folder = folder
        .canonicalize()
        .map_err(|_| "Selected folder is unavailable")?;
    let existing = load(&identity)?;
    let mut binding = match existing {
        Some(b) if b.folder == folder => b,
        _ => Binding {
            identity,
            folder,
            baseline: BTreeMap::new(),
            observed: BTreeMap::new(),
        },
    };
    let result = scan(&mut binding)?;
    save(&binding)?;
    Ok(Some(result))
}
#[cfg(test)]
mod tests {
    use super::*;
    struct Scratch(PathBuf);
    impl Scratch {
        fn new() -> Self {
            let path = std::env::temp_dir().join(format!(
                "storygraph-native-smoke-{}-{}",
                std::process::id(),
                std::time::SystemTime::now()
                    .duration_since(std::time::UNIX_EPOCH)
                    .unwrap()
                    .as_nanos()
            ));
            fs::create_dir(&path).unwrap();
            TEST_STORAGE.with(|s| *s.borrow_mut() = Some(path.join("isolated-app-data")));
            Self(path)
        }
    }
    impl Drop for Scratch {
        fn drop(&mut self) {
            TEST_STORAGE.with(|s| *s.borrow_mut() = None);
            assert!(self
                .0
                .canonicalize()
                .unwrap()
                .starts_with(std::env::temp_dir().canonicalize().unwrap()));
            assert!(self
                .0
                .file_name()
                .unwrap()
                .to_string_lossy()
                .starts_with("storygraph-native-smoke-"));
            fs::remove_dir_all(&self.0).unwrap();
        }
    }
    fn identity(project: &str) -> Identity {
        Identity {
            backend_url: "http://127.0.0.1:9999".into(),
            workspace_id: "synthetic-workspace".into(),
            project_id: project.into(),
        }
    }
    #[test]
    fn isolated_native_selection_persistence_rebind_and_bounded_reads() {
        let scratch = Scratch::new();
        let folder = scratch.0.join("book");
        fs::create_dir(&folder).unwrap();
        fs::write(folder.join("chapter.md"), b"synthetic chapter").unwrap();
        fs::write(folder.join("unsupported.pdf"), b"synthetic pdf").unwrap();
        fs::write(folder.join("~temporary.md"), b"temporary").unwrap();
        let large = fs::File::create(folder.join("large.txt")).unwrap();
        large.set_len(MAX_FILE + 1).unwrap();
        drop(large);
        // This is exactly the picker-result finalizer. No native dialog or private workspace is touched.
        let selected = finalize_selection(identity("__onboarding__"), folder.clone())
            .unwrap()
            .unwrap();
        assert_eq!(selected.files.len(), 1);
        assert!(selected.skipped >= 3);
        let entry = &selected.files[0];
        assert_eq!(
            read_saved(
                identity("__onboarding__"),
                selected.binding_id.clone(),
                entry.relative_path.clone(),
                entry.sha256.clone()
            )
            .unwrap(),
            b"synthetic chapter"
        );
        assert!(read_saved(
            identity("__onboarding__"),
            "stale-binding".into(),
            entry.relative_path.clone(),
            entry.sha256.clone()
        )
        .is_err());
        assert!(read_saved(
            identity("__onboarding__"),
            selected.binding_id.clone(),
            "../private.txt".into(),
            entry.sha256.clone()
        )
        .is_err());
        assert!(scan_saved(identity("unrelated-project")).unwrap().is_none());
        assert!(work_folder_rebind(
            identity("__onboarding__"),
            identity("new-book"),
            "stale".into()
        )
        .is_err());
        work_folder_rebind(
            identity("__onboarding__"),
            identity("new-book"),
            selected.binding_id.clone(),
        )
        .unwrap();
        let reopened = scan_saved(identity("new-book")).unwrap().unwrap();
        assert_eq!(reopened.binding_id, selected.binding_id);
        assert_eq!(reopened.files[0].change, "added");
        work_folder_acknowledge(
            identity("new-book"),
            reopened.binding_id.clone(),
            vec![AckFile {
                relative_path: entry.relative_path.clone(),
                sha256: entry.sha256.clone(),
            }],
        )
        .unwrap();
        assert_eq!(
            scan_saved(identity("new-book")).unwrap().unwrap().files[0].change,
            "unchanged"
        );
        fs::write(folder.join("chapter.md"), b"changed synthetic chapter").unwrap();
        assert!(read_saved(
            identity("new-book"),
            selected.binding_id.clone(),
            entry.relative_path.clone(),
            entry.sha256.clone()
        )
        .is_err());
        assert_eq!(
            scan_saved(identity("new-book")).unwrap().unwrap().files[0].change,
            "modified"
        );
        // Oversize is a skipped existing file, never a false missing-file assertion.
        fs::OpenOptions::new()
            .write(true)
            .open(folder.join("chapter.md"))
            .unwrap()
            .set_len(MAX_FILE + 1)
            .unwrap();
        assert!(scan_saved(identity("new-book"))
            .unwrap()
            .unwrap()
            .missing
            .is_empty());
        fs::remove_file(folder.join("chapter.md")).unwrap();
        assert_eq!(
            scan_saved(identity("new-book")).unwrap().unwrap().missing,
            vec!["chapter.md"]
        );
        // A depth-limited traversal cannot establish missing files.
        let mut deep = folder.clone();
        for _ in 0..14 {
            deep = deep.join("deep");
            fs::create_dir(&deep).unwrap();
        }
        let incomplete = scan_saved(identity("new-book")).unwrap().unwrap();
        assert!(incomplete.limited);
        assert!(incomplete.missing.is_empty());
        let mut other = identity("other-book");
        other.workspace_id = "other-workspace".into();
        assert!(
            work_folder_rebind(identity("__onboarding__"), other, selected.binding_id).is_err()
        );
    }
    #[cfg(windows)]
    #[test]
    fn windows_junctions_are_never_scanned_or_read() {
        let scratch = Scratch::new();
        let folder = scratch.0.join("book");
        let outside = scratch.0.join("outside");
        fs::create_dir(&folder).unwrap();
        fs::create_dir(&outside).unwrap();
        fs::write(outside.join("private.md"), b"synthetic outside").unwrap();
        let linked = folder.join("linked");
        let status = std::process::Command::new("cmd.exe")
            .args(["/D", "/C", "mklink", "/J"])
            .arg(&linked)
            .arg(&outside)
            .output()
            .unwrap();
        if !status.status.success() {
            eprintln!("SKIPPED native junction exercise: synthetic junction creation is unavailable in this environment ({}).",String::from_utf8_lossy(&status.stderr).trim());
            return;
        }
        let result = finalize_selection(identity("junction-test"), folder.clone())
            .unwrap()
            .unwrap();
        assert!(result.files.is_empty());
        assert!(result.skipped >= 1);
        assert!(checked_path(&folder.canonicalize().unwrap(), "linked/private.md").is_err());
        assert!(finalize_selection(identity("junction-root"), linked.clone()).is_err());
        fs::remove_dir(linked).unwrap();
    }
    #[test]
    fn scans_preserve_unacknowledged_changes_and_report_missing() {
        let folder = std::env::temp_dir().join(format!(
            "storygraph-folder-test-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir(&folder).unwrap();
        fs::write(folder.join("chapter.md"), b"synthetic first").unwrap();
        let mut binding = Binding {
            identity: Identity {
                backend_url: "test".into(),
                workspace_id: "test".into(),
                project_id: "test".into(),
            },
            folder: folder.canonicalize().unwrap(),
            baseline: BTreeMap::new(),
            observed: BTreeMap::new(),
        };
        assert_eq!(scan(&mut binding).unwrap().files[0].change, "added");
        assert_eq!(scan(&mut binding).unwrap().files[0].change, "added");
        binding.baseline = binding.observed.clone();
        assert_eq!(scan(&mut binding).unwrap().files[0].change, "unchanged");
        fs::write(folder.join("chapter.md"), b"synthetic second").unwrap();
        assert_eq!(scan(&mut binding).unwrap().files[0].change, "modified");
        let encoded = serde_json::to_vec(&binding).unwrap();
        let mut restarted: Binding = serde_json::from_slice(&encoded).unwrap();
        assert_eq!(scan(&mut restarted).unwrap().files[0].change, "modified");
        fs::remove_file(folder.join("chapter.md")).unwrap();
        assert_eq!(scan(&mut restarted).unwrap().missing, vec!["chapter.md"]);
        fs::remove_dir(&folder).unwrap();
    }
    #[test]
    fn paths_are_relative() {
        assert!(safe_relative("chapters/a.md"));
        assert!(!safe_relative("../a.md"));
        assert!(!safe_relative("C:\\secret.txt"));
        assert!(!safe_relative("/secret.txt"));
    }
    #[test]
    fn strong_identity_hash() {
        assert_eq!(
            digest(b"abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
    }
}
