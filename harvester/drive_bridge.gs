/**
 * IEMLM Drive bridge — Google Apps Script web app.
 *
 * Lets the GitHub Actions harvester read and write its working files in ONE Drive folder
 * (IEMLM / Population / Harvest) instead of committing them to the repository.
 *
 * Setup (once):
 *  1. script.google.com → New project → paste this file.
 *  2. Project Settings → Script properties → add:
 *       BRIDGE_TOKEN = a long random string (same value as the GitHub secret DRIVE_BRIDGE_TOKEN)
 *       FOLDER_ID    = id of the Drive folder "Harvest"
 *  3. Deploy → New deployment → Web app → Execute as: Me · Who has access: Anyone.
 *     Copy the web app URL into the GitHub secret DRIVE_BRIDGE_URL.
 *
 * Only plain file names inside that folder are accepted ("raw__IT-2024.json.gz" style, no paths).
 */
const NAME_RE = /^[A-Za-z0-9_.\-]{1,120}$/;

function folder_() {
  return DriveApp.getFolderById(PropertiesService.getScriptProperties().getProperty('FOLDER_ID'));
}

function authorized_(token) {
  const expected = PropertiesService.getScriptProperties().getProperty('BRIDGE_TOKEN');
  return expected && token && token === expected;
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

/** GET ?token=…&name=… → {ok, name, b64} ; GET ?token=…&list=1 → {ok, files:[…]} */
function doGet(e) {
  const p = e.parameter || {};
  if (!authorized_(p.token)) return json_({ok: false, error: 'unauthorized'});
  const f = folder_();
  if (p.list) {
    const out = [];
    const it = f.getFiles();
    while (it.hasNext()) { const x = it.next(); out.push({name: x.getName(), size: x.getSize(), updated: x.getLastUpdated()}); }
    return json_({ok: true, files: out});
  }
  if (!NAME_RE.test(p.name || '')) return json_({ok: false, error: 'bad name'});
  const it = f.getFilesByName(p.name);
  if (!it.hasNext()) return json_({ok: false, error: 'not found'});
  return json_({ok: true, name: p.name, b64: Utilities.base64Encode(it.next().getBlob().getBytes())});
}

/** POST {token, name, b64} → creates or replaces the file. */
function doPost(e) {
  let body;
  try { body = JSON.parse(e.postData.contents); } catch (err) { return json_({ok: false, error: 'bad json'}); }
  if (!authorized_(body.token)) return json_({ok: false, error: 'unauthorized'});
  if (!NAME_RE.test(body.name || '')) return json_({ok: false, error: 'bad name'});
  const bytes = Utilities.base64Decode(body.b64 || '');
  const f = folder_();
  const it = f.getFilesByName(body.name);
  if (it.hasNext()) {
    const file = it.next();
    file.setTrashed(true);  // keep previous version in Drive trash for 30 days
  }
  f.createFile(Utilities.newBlob(bytes, 'application/octet-stream', body.name));
  return json_({ok: true, name: body.name, bytes: bytes.length});
}

/** Run once from the editor: stores FOLDER_ID and a fresh random BRIDGE_TOKEN, shown only in your execution log. */
function setup() {
  const props = PropertiesService.getScriptProperties();
  props.setProperty('FOLDER_ID', '1WBiuPlhpDDcEYwUiJ8bZrQplyPfxXICB');
  if (!props.getProperty('BRIDGE_TOKEN')) {
    props.setProperty('BRIDGE_TOKEN', (Utilities.getUuid() + Utilities.getUuid()).replace(/-/g, ''));
  }
  DriveApp.getFolderById(props.getProperty('FOLDER_ID')).getName(); // triggers Drive authorization
  Logger.log('Copia questo valore nel segreto GitHub DRIVE_BRIDGE_TOKEN: ' + props.getProperty('BRIDGE_TOKEN'));
}
