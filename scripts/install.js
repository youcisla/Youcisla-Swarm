#!/usr/bin/env node
/**
 * install.js — Cross-platform installer for Youcisla Swarm.
 *
 * Node.js >=22.14. Zero external dependencies. Mirrors the architecture used by
 * ECC and Ruflo: one Node entry point, thin shell wrappers (.sh/.bat/.ps1)
 * delegate to it.
 *
 * Usage:
 *   node scripts/install.js                          # auto-detect harness
 *   node scripts/install.js --harness=claude-code    # explicit target
 *   node scripts/install.js --harness=claude-code --dry-run
 *   node scripts/install.js --manual                 # print instructions
 *   node scripts/install.js --list                   # list all targets
 *   node scripts/install.js --harness=zed --copy     # portable copy
 *   node scripts/install.js --all                    # every tool found here
 *   node scripts/install.js --status                 # what is installed
 *   node scripts/install.js --uninstall              # take it all back out
 *   node scripts/install.js --rollback               # return to the last version
 *
 * Every target gets each skill as a direct child of its documented skills
 * root. Run --list for the current targets; docs/harness-compatibility.md
 * has the path matrix and dos/don'ts.
 *
 * Link strategy:
 *   1. directory symlink (junction on Windows, no admin rights needed)
 *   2. hard link for files on Windows
 *   3. recursive copy
 */

import { existsSync, lstatSync, mkdirSync, rmSync, symlinkSync, linkSync, cpSync,
         readdirSync, statSync, copyFileSync, readFileSync, writeFileSync,
         realpathSync, unlinkSync, readlinkSync, rmdirSync, openSync, closeSync,
         renameSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { basename, dirname, join, relative, resolve, sep } from 'node:path';
import { homedir, platform, arch } from 'node:os';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';
import { TOOLS } from '../hooks/workmap/adapters.js';

// ---------- paths ----------
const __filename = fileURLToPath(import.meta.url);
const __dirname  = dirname(__filename);
const REPO       = resolve(__dirname, '..');

// ---------- helpers (defined first) ----------
// While set, the harness installers only report which folders and files they
// use. Status, uninstall and rollback read their paths from there.
let collecting = null;

function log(...args) { if (!collecting) console.log(...args); }
function vlog(...args) { if (opts.verbose) console.log('  ·', ...args); }
function err(...args) { console.error('  ✗', ...args); }

// npx, `pnpm dlx`, `yarn dlx` and bunx unpack into a cache that is deleted
// later. Links into it would dangle, so those runs copy instead.
function runsFromPackageCache(path) {
  return path.split(/[\\/]/).some((part) =>
    part === '_npx' || /^dlx(-|$)/.test(part) || /^bunx-/.test(part));
}

function home() {
  return process.env.HOME || process.env.USERPROFILE || homedir();
}

function osKind() {
  const p = platform();
  if (p === 'win32') return 'windows';
  if (p === 'darwin') return 'macos';
  return 'linux';
}

function firstExisting(...paths) {
  return paths.find((p) => existsSync(p)) || paths[0];
}

function hermesRoot() {
  return firstExisting(
    join(home(), '.hermes'),
    join(home(), 'AppData', 'Local', 'hermes'),
  );
}

function kimiRoot() {
  return firstExisting(join(home(), '.kimi-code'), join(home(), '.kimi'));
}

function zedConfigRoot() {
  if (platform() === 'win32') {
    return join(process.env.APPDATA || join(home(), 'AppData', 'Roaming'), 'Zed');
  }
  return join(home(), '.config', 'zed');
}

function detectHarnesses() {
  const h = home();
  const candidates = [
    { name: 'claude-code',  path: join(h, '.claude') },
    { name: 'codex',        path: join(h, '.codex') },
    { name: 'cursor',       path: join(h, '.cursor') },
    { name: 'hermes',       path: join(h, '.hermes') },
    { name: 'hermes',       path: join(h, 'AppData', 'Local', 'hermes') },
    { name: 'opencode',     path: join(h, '.config', 'opencode') },
    { name: 'antigravity',  path: join(h, '.gemini', 'config') },
    { name: 'codebuddy',    path: join(h, '.codebuddy') },
    { name: 'joycode',      path: join(h, '.joycode') },
    { name: 'qwen',         path: join(h, '.qwen') },
    { name: 'kimi',         path: join(h, '.kimi-code') },
    { name: 'kimi',         path: join(h, '.kimi') },
    { name: 'openclaw',     path: join(h, '.openclaw') },
    { name: 'zed',          path: zedConfigRoot() },
    { name: 'gemini-cli',   path: join(h, '.gemini') },
  ];
  return [...new Set(candidates.filter((c) => existsSync(c.path)).map((c) => c.name))];
}

/**
 * linkOrCopy — try symlink, then hard link, then copy.
 * Mirrors the bash version's 3-tier fallback.
 */
function linkOrCopy(src, dst, { force = true, copy = false } = {}) {
  if (!existsSync(src)) {
    err(`source missing: ${src}`);
    return false;
  }
  // Remove existing target if requested
  const dstExists = existsSync(dst) || (() => { try { lstatSync(dst); return true; } catch { return false; } })();
  if (dstExists) {
    if (!force) {
      vlog(`skip (exists): ${dst}`);
      return false;
    }
    try { rmSync(dst, { recursive: true, force: true }); } catch {}
  }

  if (copy) {
    try {
      cpSync(resolve(src), dst, { recursive: true, dereference: false });
      vlog(`copied ${dst}`);
      return true;
    } catch (e) {
      err(`copy failed for ${dst}: ${e.message}`);
      return false;
    }
  }

  // Try 1: symlink. Windows directory junctions need no admin rights;
  // file symlinks do, so files fall through to hard links below.
  try {
    const isDir = statSync(src).isDirectory();
    const type = isDir ? (platform() === 'win32' ? 'junction' : 'dir') : 'file';
    symlinkSync(resolve(src), dst, type);
    vlog(`linked ${dst}`);
    return true;
  } catch (e) { vlog(`symlink failed: ${e.code}`); }

  // Try 2: hard link (works for files on NTFS; not directories)
  try {
    linkSync(resolve(src), dst);
    vlog(`hard-linked ${dst}`);
    return true;
  } catch (e) { vlog(`hard link failed: ${e.code}`); }

  // Try 3: recursive copy
  try {
    cpSync(resolve(src), dst, { recursive: true, dereference: false });
    vlog(`copied ${dst}`);
    return true;
  } catch (e) {
    err(`copy failed for ${dst}: ${e.message}`);
    return false;
  }
}

function ensureDir(p) {
  mkdirSync(p, { recursive: true });
}

function rmIfExists(p) {
  try { rmSync(p, { recursive: true, force: true }); } catch {}
}

function lstatOrNull(p) {
  try { return lstatSync(p); } catch { return null; }
}

function existsLstat(p) {
  return lstatOrNull(p) !== null;
}

// ---------- skill discovery ----------
// Harnesses scan skills as direct children of a skills root. The repo keeps
// them grouped under core/ and optional/, so every adapter installs one link
// per skill instead of linking the grouped tree.
const SKILL_ROOTS = [join(REPO, 'skills', 'core'), join(REPO, 'skills', 'optional')];
const MANAGED_MARKER = '.youcisla-swarm-installed.json';

// Names from before the product was renamed from Agent Foundry. They are read
// so an upgrade replaces the old install instead of adding a second one.
const LEGACY_NAME = 'agent-foundry';
// The marketplace keeps the project's old name, so that old installs find updates.
const MARKETPLACE = LEGACY_NAME;
const PLUGIN = `youcisla-swarm@${MARKETPLACE}`;
const OLD_PLUGIN = `${LEGACY_NAME}@${MARKETPLACE}`;
const PLUGIN_SOURCE = 'youcisla/Youcisla-Swarm';
const LEGACY_MARKER = '.agent-foundry-installed.json';

// Every version of the user-side files this installer has shipped before. A
// file with one of these hashes was never edited, so it can be updated.
const SHIPPED_BEFORE = new Set([
  // .cursor/rules/agent-foundry-orchestrator.mdc
  '331c90976c05e8033ff3816d26c4d538bd87003745ac640cfd51633e55541263',
  // .cursor/rules/agent-foundry-skills.mdc
  '9281a245d21f4c2fffedb07b751ef81afeb23cc6f2d2a723d9f16e0f11bfd143',
  'f3a9210eaf9aedbec5c084635655bbf37fee3af7ec12e149c5231ed0d595e10c',
  '08dda0f857a2a6b19129a3cd4d4bddc0107670d29e2620c477adcd9eeae3ac54',
  '0d8132f3713acf5cadb931a8f159e4ffc8457c064180901d222c1bb413591a47',
  // .cursor/hooks.json
  '6135bfa7bf7f7ea0b063bc661999a7f5433f3ca98dc5a7ea7ab283080eb0cd6a',
  // .antigravity/rules/agent-foundry.md
  '3daf609d0f7574d76f892399a8e5de8ce37866aca06b23ae3fbab22d0a56c4f6',
  '6a37d410ebd87954430fb345520a751ff48317b04ff5b779a69c4d231630066e',
  // .codebuddy/commands/af.md
  '5fb8e23cfb23346e956c202d094eee84355fc692c063340c9102e9f414c47db7',
  // .joycode/commands/af.md
  '8618c4aca88cb779b03a8edf53c08fe0ba45ab3e7305f3f34be1e27852c77744',
  // .opencode/instructions/PLAN.md
  '6ac65592a2e5e0bddf735b0b5a9c6a465eeefd58e57b501db49c1955bfa0fff2',
  // .opencode/instructions/VERIFY.md
  '812a153186c569126f1e464f94b39513b5bca7e9702a80d20f0fbcb61f1e5856',
  // .codex/AGENTS.md
  'fc791b5df29db119ac95e2a0e895738817c9653943e3af61c8b46a953af725e4',
  '48d515a3df80ba4ce0b87b1fcc3eb90716a72e190cc16b2d6ededdb1714f2e74',
  '6c344c3754a2d11a3061d2ee5c703368041e299bd391d8640c9e36dff2a44bce',
  'c0ea97f4268b508495b4f0eafb3d5b50933236fae294524fe74e2ca09f70e078',
  'cba8eb365ccdc1aded02349a07409a80aa29785e53bfcfb9c44dfc8aed7887ae',
  '29d5b9508cb331566b4a31cdb7e64d7c6d87acaad4f52cde1908de810540378f',
  '58064f5f9408f86c55054e6b59d2056f160fb8e305c6af28e8352984eac90761',
  '4fc7c4c52fd7f250d144884d08111906f329194f95bc6ce9c2843119f8ebf2e1',
  // .gemini/AGENTS.md
  '3bd702a3f6c08c1eb85365d582c77450ece737fe19e02c74ad71daae5bc21d38',
  '399f9812eb996296bf6764206a5fd02f1a89760e5203a5787e5402d89c94e74f',
  'bbea09d7801cc0b2218f0c9cc5f8b55a0714e98da6e4d3bf412141075b735582',
  'f2e8894fdda4e31823a288a4b6e2dcf3b404f90b429edd63866b884c30b5ac46',
  '6f6dc91f9b8413d8a46175e4501a1273078cd2337dfa58260450aea7b6283b6d',
  '7b74242ac66d505407c77746123cbcc183153cb6d6134398a5ad5e978ebb4008',
  // .antigravity/rules/youcisla-swarm.md
  '8fa15b2e99b909aceb5da6bb060ff132e287c2cd2530c8a4485ce4de81adde72',
]);

function isUneditedOldCopy(path) {
  try {
    const hash = sha256File(path);
    return SHIPPED_BEFORE.has(hash) || readState().files[path] === hash;
  } catch { return false; }
}

// Remove an old file only when it is exactly what an earlier version wrote.
function retireOldFile(path) {
  if (!existsLstat(path)) return;
  if (isUneditedOldCopy(path)) {
    rmIfExists(path);
    vlog(`removed old copy: ${path}`);
  } else {
    log(`  ! kept ${path}: it was edited; review it and delete it if it is not needed`);
  }
}

function removeIfEmpty(dir) {
  try { rmdirSync(dir); } catch {}
}

// Remove the skills this installer put in a folder it no longer uses. By
// default that is a folder managed under the old name.
function retireOldSkills(target, marker = LEGACY_MARKER) {
  if (!existsLstat(join(target, marker))) return true;
  let old;
  try {
    old = readManaged(target);
  } catch (e) {
    if (!(e instanceof MarkerError)) throw e;
    markerGuidance(target, e.message);
    return false;
  }
  let ok = true;
  for (const name of old.skills) {
    ok = removeOwnedEntry(target, name, old.entryMap.get(name)).removed && ok;
  }
  if (ok) {
    rmIfExists(join(target, marker));
    rmIfExists(join(target, `${marker}.sig`));
    removeIfEmpty(target);
  }
  return ok;
}

// Gemini CLI writes this file into every extension it installs or links.
const GEMINI_INSTALL_RECORD = '.gemini-extension-install.json';

// Remove the extension that versions up to 0.8.0 wrote straight into the
// Gemini folder. One that Gemini installed itself is left alone.
function retireWrittenExtension(ext) {
  if (!existsLstat(ext) || existsLstat(join(ext, GEMINI_INSTALL_RECORD))) return;
  const skills = join(ext, 'skills');
  const ours = [ext, skills].some((dir) => existsLstat(join(dir, MANAGED_MARKER)));
  if (!ours) return;
  retireOldSkills(ext, MANAGED_MARKER);
  retireOldSkills(skills, MANAGED_MARKER);
  if (existsLstat(skills)) {
    log(`  ! kept ${ext}: it holds files this installer did not write`);
    return;
  }
  rmIfExists(join(ext, 'gemini-extension.json'));
  retireOldFile(join(ext, 'GEMINI.md'));
  removeIfEmpty(ext);
}

function markerPath(target) {
  const marker = join(target, MANAGED_MARKER);
  const legacy = join(target, LEGACY_MARKER);
  return !existsLstat(marker) && existsLstat(legacy) ? legacy : marker;
}

function sha256File(path) {
  return createHash('sha256').update(readFileSync(path)).digest('hex');
}

function frontmatterSha256(path) {
  const text = readFileSync(path, 'utf8')
    .replace(/^/, '')
    .replace(/\r\n?/g, '\n');
  if (!text.startsWith('---\n')) {
    return createHash('sha256').update('').digest('hex');
  }
  const end = text.indexOf('\n---', 4);
  const body = end === -1 ? '' : text.slice(4, end);
  return createHash('sha256').update(body).digest('hex');
}

function skillSources() {
  const sources = [];
  for (const root of SKILL_ROOTS) {
    if (!existsSync(root)) continue;
    for (const entry of readdirSync(root, { withFileTypes: true })) {
      if (!entry.isDirectory()) continue;
      const dir = join(root, entry.name);
      if (existsSync(join(dir, 'SKILL.md'))) sources.push(dir);
    }
  }
  return sources.sort((a, b) => basename(a).localeCompare(basename(b)));
}

function insideRepo(p) {
  try {
    return realpathSync(p).startsWith(realpathSync(REPO) + sep);
  } catch {
    return false;
  }
}

// Manifest schema. Version 2 is accepted for upgrades from older installs;
// version 3 adds a per-entry file inventory so copied trees can be proven
// unchanged before removal.
const MANIFEST_VERSION = 3;
const LOCK_NAME = '.youcisla-swarm-install.lock';
const LOCK_TIMEOUT_MS = 15000;
const LOCK_RETRY_MS = 50;
const STALE_LOCK_MS = 120000;
const SKILL_ID_RE = /^[a-z0-9][a-z0-9-]*$/;
const RESERVED_NAMES = new Set([
  'con', 'prn', 'aux', 'nul',
  ...Array.from({ length: 9 }, (_, i) => `com${i + 1}`),
  ...Array.from({ length: 9 }, (_, i) => `lpt${i + 1}`),
]);

class MarkerError extends Error {}

function isValidSkillId(name) {
  return typeof name === 'string'
    && SKILL_ID_RE.test(name)
    && !RESERVED_NAMES.has(name)
    && name === basename(name)
    && !name.includes('/')
    && !name.includes('\\');
}

function readManaged(target) {
  const marker = markerPath(target);
  if (!existsLstat(marker)) return { skills: [], entries: [], entryMap: new Map(), data: null };
  let data;
  try {
    data = JSON.parse(readFileSync(marker, 'utf8'));
  } catch {
    throw new MarkerError(`${marker} is not valid JSON`);
  }
  if (!data || typeof data !== 'object' || Array.isArray(data)) {
    throw new MarkerError(`${marker} is not a marker object`);
  }
  // The first installer wrote no version. It made links only, and those are safe to
  // replace. A real folder in its list has no recorded files, so it always stays.
  const isFirst = data.manifest_version === undefined && data.mode === 'link' && data.package === '@youcisla/agent-foundry';
  if (!isFirst && data.manifest_version !== 2 && data.manifest_version !== MANIFEST_VERSION) {
    throw new MarkerError(
      `${marker} has unsupported manifest_version ${JSON.stringify(data.manifest_version)}`);
  }
  if (!Array.isArray(data.skills)) {
    throw new MarkerError(`${marker} has no skills array`);
  }
  const seen = new Set();
  for (const name of data.skills) {
    if (!isValidSkillId(name)) {
      throw new MarkerError(`${marker} contains unsafe skill id ${JSON.stringify(name)}`);
    }
    if (seen.has(name)) throw new MarkerError(`${marker} lists ${name} twice`);
    seen.add(name);
  }
  const entries = Array.isArray(data.entries) ? data.entries : [];
  const entryMap = new Map();
  for (const entry of entries) {
    if (!entry || typeof entry !== 'object' || !isValidSkillId(entry.name)) {
      throw new MarkerError(`${marker} has a malformed entry`);
    }
    if (entryMap.has(entry.name)) {
      throw new MarkerError(`${marker} has duplicate entry ${entry.name}`);
    }
    if (!seen.has(entry.name)) {
      throw new MarkerError(`${marker} entry ${entry.name} is not in skills`);
    }
    if (entry.files !== undefined) {
      if (!entry.files || typeof entry.files !== 'object' || Array.isArray(entry.files)) {
        throw new MarkerError(`${marker} entry ${entry.name} has a malformed inventory`);
      }
    }
    entryMap.set(entry.name, entry);
  }
  return { skills: data.skills, entries, entryMap, data };
}

function markerGuidance(target, message) {
  err(`refusing to modify ${target}: ${message}`);
  err(`repair: inspect ${markerPath(target)}. If its entries are correct,`);
  err('        delete that marker and re-run the installer; otherwise restore it from a backup.');
}

function writeManaged(target, skills, entries = []) {
  writeFileSync(join(target, MANAGED_MARKER), JSON.stringify({
    package: '@youcisla/youcisla-swarm',
    version: pkgVersion(),
    repo: REPO,
    mode: opts.copy ? 'copy' : 'link',
    manifest_version: MANIFEST_VERSION,
    generated_at: new Date().toISOString(),
    skills,
    entries,
  }, null, 2) + '\n');
  rmIfExists(join(target, LEGACY_MARKER));
  rmIfExists(join(target, `${LEGACY_MARKER}.sig`));
}

// Complete copied-tree inventory: hashes, directories, and link targets.
// Directory links are recorded but never traversed.
function treeInventory(root) {
  const out = {};
  function walk(dir, prefix) {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const full = join(dir, entry.name);
      const rel = prefix ? `${prefix}/${entry.name}` : entry.name;
      const st = lstatOrNull(full);
      if (!st) continue;
      if (st.isSymbolicLink()) out[rel] = `link:${readlinkSync(full)}`;
      else if (st.isDirectory()) { out[`${rel}/`] = 'dir'; walk(full, rel); }
      else if (st.isFile()) out[rel] = sha256File(full);
      else out[rel] = 'other';
    }
  }
  walk(root, '');
  return out;
}

function inventoryMatches(current, recorded) {
  const keys = Object.keys(current);
  if (keys.length !== Object.keys(recorded).length) return false;
  return keys.every((key) =>
    Object.prototype.hasOwnProperty.call(recorded, key) && recorded[key] === current[key]);
}

// Prove that `name` resolves to a direct child of `target`, lexically and on
// disk. The candidate's own link target is never resolved here.
function assertDirectChild(target, name) {
  if (!isValidSkillId(name)) throw new MarkerError(`unsafe skill id ${JSON.stringify(name)}`);
  const root = resolve(target);
  const candidate = resolve(root, name);
  if (dirname(candidate) !== root) {
    throw new MarkerError(`refusing path outside ${root}: ${candidate}`);
  }
  if (existsLstat(root) && realpathSync(dirname(candidate)) !== realpathSync(root)) {
    throw new MarkerError(`refusing non-direct child ${candidate}`);
  }
  return candidate;
}

/**
 * Remove one installer-owned entry. Links are unlinked, never followed.
 * Copied directories are removed only when their complete inventory still
 * matches the install record; otherwise the whole tree is preserved.
 */
function removeOwnedEntry(target, name, entry) {
  let candidate;
  try {
    candidate = assertDirectChild(target, name);
  } catch (e) {
    markerGuidance(target, e.message);
    return { removed: false, preserved: true };
  }
  const st = lstatOrNull(candidate);
  if (!st) return { removed: true, absent: true };
  if (st.isSymbolicLink()) {
    try {
      unlinkSync(candidate);
      vlog(`removed link: ${candidate}`);
      return { removed: true, link: true };
    } catch (e) {
      err(`could not remove link ${candidate}: ${e.message}`);
      return { removed: false };
    }
  }
  if (!st.isDirectory()) {
    err(`preserved ${candidate}: expected a directory or link, found a file`);
    return { removed: false, preserved: true };
  }
  if (!entry || !entry.files) {
    err(`preserved ${candidate}: no recorded file inventory to verify`);
    err('        review it and remove manually if it is safe to do so.');
    return { removed: false, preserved: true };
  }
  let current;
  try {
    current = treeInventory(candidate);
  } catch (e) {
    err(`preserved ${candidate}: could not read inventory (${e.message})`);
    return { removed: false, preserved: true };
  }
  if (!inventoryMatches(current, entry.files)) {
    err(`preserved ${candidate}: files were edited or added since install`);
    err('        review it and remove manually if it is safe to do so.');
    return { removed: false, preserved: true };
  }
  try {
    rmSync(candidate, { recursive: true, force: true });
    vlog(`removed stale skill: ${name}`);
    return { removed: true };
  } catch (e) {
    err(`could not remove ${candidate}: ${e.message}`);
    return { removed: false };
  }
}

/**
 * Install every skill as a direct child of `root`.
 * A manifest records what this installer created: re-runs replace only those
 * entries, so user-authored skills with the same name are never deleted.
 */
function installSkills(root, dry, { group = '', label = '' } = {}) {
  const target = group ? join(root, group) : root;
  if (collecting) {
    collecting.roots.push(target);
    return true;
  }
  const sources = skillSources();
  const names = sources.map((s) => basename(s));
  let previous;
  try {
    previous = readManaged(target);
  } catch (e) {
    if (e instanceof MarkerError) {
      markerGuidance(target, e.message);
      return false;
    }
    throw e;
  }

  if (dry) {
    log(`Would ${opts.copy ? 'copy' : 'link'} ${sources.length} skills -> ${target}`);
    return true;
  }

  try {
    ensureDir(target);
  } catch (e) {
    err(`cannot create ${target}: ${e.message}`);
    err('        check directory permissions or choose a writable harness root.');
    return false;
  }

  // Two installers racing on the same root used to interleave marker writes.
  // Serialize per target, re-read the marker under the lock, and release it
  // even when a marker error aborts the run.
  return withTargetLock(target, () => {
    let current;
    try {
      current = readManaged(target);
    } catch (e) {
      if (e instanceof MarkerError) {
        markerGuidance(target, e.message);
        return false;
      }
      throw e;
    }
    return installLockedSkills(target, sources, names, label, current);
  });
}

/**
 * Take an exclusive per-root lock so concurrent installer runs serialize.
 * A lock older than STALE_LOCK_MS is treated as abandoned and replaced.
 */
function withTargetLock(target, fn) {
  const lock = join(target, LOCK_NAME);
  const deadline = Date.now() + LOCK_TIMEOUT_MS;
  let fd = null;
  while (fd === null) {
    try {
      fd = openSync(lock, 'wx');
    } catch (e) {
      if (e.code !== 'EEXIST') {
        err(`cannot lock ${target}: ${e.message}`);
        return false;
      }
      const stat = lstatOrNull(lock);
      if (stat && Date.now() - stat.mtimeMs > STALE_LOCK_MS) {
        rmIfExists(lock);
        continue;
      }
      if (Date.now() > deadline) {
        err(`timed out waiting for another installer run in ${target}`);
        return false;
      }
      sleepMs(LOCK_RETRY_MS);
    }
  }
  try {
    return fn();
  } finally {
    try { closeSync(fd); } catch {}
    rmIfExists(lock);
  }
}

function sleepMs(ms) {
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
}

function installLockedSkills(target, sources, names, label, previous) {
  savePrevious(target, previous, sources);

  // Drop entries this installer owned that no longer exist upstream. Only
  // unchanged, fully recorded trees are removed; anything else is preserved.
  for (const stale of previous.skills) {
    if (!names.includes(stale)) {
      removeOwnedEntry(target, stale, previous.entryMap.get(stale));
    }
  }

  let installed = 0;
  let ok = true;
  const managed = [];
  const entries = [];
  for (const src of sources) {
    const name = basename(src);
    if (!isValidSkillId(name)) {
      err(`refusing unsafe skill directory name: ${JSON.stringify(name)}`);
      ok = false;
      continue;
    }
    const dst = join(target, name);
    const exists = existsLstat(dst);

    if (exists) {
      const owned = previous.skills.includes(name) || insideRepo(dst);
      if (!owned) {
        log(`  ! skipped ${name}: unmanaged skill already exists at ${dst}`);
        continue;
      }
      const removal = removeOwnedEntry(target, name, previous.entryMap.get(name));
      if (!removal.removed) {
        log(`  ! skipped ${name}: existing install preserved at ${dst}`);
        ok = false;
        continue;
      }
    }

    if (linkOrCopy(src, dst, { force: false, copy: opts.copy })) {
      installed++;
      managed.push(name);
      const skillMd = join(src, 'SKILL.md');
      entries.push({
        name,
        sha256: sha256File(skillMd),
        frontmatter_sha256: frontmatterSha256(skillMd),
        installed_at: new Date().toISOString(),
        ...(opts.copy ? { files: treeInventory(src) } : {}),
      });
    } else {
      ok = false;
    }
  }

  writeManaged(target, managed, entries);
  log(`  ${installed}/${sources.length} skills ${opts.copy ? 'copied' : 'linked'}${label ? ` for ${label}` : ''}`);
  return ok && installed === sources.length;
}

function sameFileContent(a, b) {
  try { return sha256File(a) === sha256File(b); } catch { return false; }
}

// Missing-only copy: an existing file is never overwritten. Identical files
// are left alone; differing files are reported for a manual merge.
function copyFileIfMissing(src, dst, dry) {
  if (!existsSync(src)) return true;
  if (collecting) {
    collecting.files.push({ src, dst });
    return true;
  }
  if (existsLstat(dst)) {
    if (sameFileContent(src, dst)) {
      vlog(`unchanged: ${dst}`);
      return true;
    }
    if (!isUneditedOldCopy(dst)) {
      err(`conflict: ${dst} differs from ${src}; not overwritten`);
      log(`    merge manually, then re-run: ${src} -> ${dst}`);
      return false;
    }
  }
  if (dry) {
    log(`Would copy: ${src} -> ${dst} (only if missing)`);
    return true;
  }
  ensureDir(dirname(dst));
  copyFileSync(src, dst);
  log(`  ✓ copied ${dst}`);
  return true;
}

const SHARED_SKILLS = () => join(home(), '.agents', 'skills');
// Dedicated root for the CLI indexer, so `youcisla-swarm plan` ranks only
// Youcisla Swarm skills instead of every third-party skill in a harness root.
// An old config directory stays in use until `youcisla-swarm migrate` moves it.
const INDEX_SKILLS = () => {
  const config = join(home(), '.config');
  const old = join(config, LEGACY_NAME);
  const current = join(config, 'youcisla-swarm');
  return join(existsSync(old) && !existsSync(current) ? old : current, 'skills');
};
const GEMINI_EXTENSION = () => join(dirname(INDEX_SKILLS()), 'gemini-extension');

function pkgVersion() {
  try {
    return JSON.parse(readFileSync(join(REPO, 'package.json'), 'utf8')).version;
  } catch {
    return '0.0.0';
  }
}

function copyFiles(srcDir, dstDir, dry, { ext = null, label = '' } = {}) {
  if (!existsSync(srcDir)) return true;
  const files = readdirSync(srcDir, { withFileTypes: true })
    .filter((e) => e.isFile() && (!ext || e.name.endsWith(ext)))
    .map((e) => e.name);
  if (collecting) {
    collecting.files.push(...files.map((f) => ({ src: join(srcDir, f), dst: join(dstDir, f) })));
    return true;
  }
  if (dry) {
    log(`Would copy: ${srcDir}/${ext ? '*' + ext : '*'} -> ${dstDir} (only if missing)`);
    return true;
  }
  ensureDir(dstDir);
  let ok = true;
  let copied = 0;
  for (const f of files) {
    const src = join(srcDir, f);
    const dst = join(dstDir, f);
    if (existsLstat(dst)) {
      if (sameFileContent(src, dst)) {
        vlog(`unchanged: ${dst}`);
        continue;
      }
      if (!isUneditedOldCopy(dst)) {
        err(`conflict: ${dst} differs from ${src}; not overwritten`);
        log(`    merge manually, then re-run: ${src} -> ${dst}`);
        ok = false;
        continue;
      }
    }
    copyFileSync(src, dst);
    copied++;
  }
  if (copied) log(`  ✓ copied ${copied} ${label || 'file(s)'} -> ${dstDir}`);
  return ok;
}

// Commands the user still has to run, printed after everything else.
const nextSteps = [];

// ---------- agents and work map for tools without a plugin system ----------
/** The agents of this repository: name, description, prompt, and if they only look. */
function agentSources() {
  const root = join(REPO, 'agents');
  return readdirSync(root).filter((name) => existsSync(join(root, name, 'AGENT.md'))).map((name) => {
    const [, head, body] = readFileSync(join(root, name, 'AGENT.md'), 'utf8').replace(/\r\n/g, '\n')
      .match(/^---\n([\s\S]*?)\n---\n([\s\S]*)$/);
    return {
      name,
      description: JSON.parse(head.match(/^description: (".*")$/m)[1]),
      onlyLooks: !/^tools: .*\b(Bash|Edit|Write)\b/m.test(head),
      prompt: body.trim(),
    };
  });
}

const page = (fields, prompt) => `---\n${fields.filter(Boolean).join('\n')}\n---\n\n${prompt}\n`;

// How each tool wants an agent written. JSON strings are valid in YAML and TOML.
const AGENT_FORMATS = {
  codex: {
    folder: () => join(home(), '.codex', 'agents'),
    ext: '.toml',
    write: (a) => [
      `name = ${JSON.stringify(a.name)}`,
      `description = ${JSON.stringify(a.description)}`,
      ...(a.onlyLooks ? ['sandbox_mode = "read-only"'] : []),
      `developer_instructions = ${JSON.stringify(a.prompt)}`,
      '',
    ].join('\n'),
  },
  cursor: {
    folder: () => join(home(), '.cursor', 'agents'),
    ext: '.md',
    write: (a) => page([`name: ${a.name}`, `description: ${JSON.stringify(a.description)}`, 'model: inherit',
      a.onlyLooks && 'readonly: true'], a.prompt),
  },
  'gemini-cli': {
    folder: () => join(home(), '.gemini', 'agents'),
    ext: '.md',
    write: (a) => page([`name: ${a.name}`, `description: ${JSON.stringify(a.description)}`, 'kind: local',
      a.onlyLooks && 'tools: [read_file, grep_search, glob, list_directory]'], a.prompt),
  },
  opencode: {
    folder: () => join(home(), '.config', 'opencode', 'agents'),
    ext: '.md',
    // Version 1 reads `permission`, version 2 `permissions`. Each ignores the other.
    write: (a) => page([`description: ${JSON.stringify(a.description)}`, 'mode: subagent',
      a.onlyLooks && ['permission:', '  edit: deny', '  bash: deny', 'permissions:', ...['edit', 'shell'].flatMap((action) => [
        `  - action: ${action}`, '    resource: "*"', '    effect: deny'])].join('\n')], a.prompt),
  },
};

const sha256Text = (text) => createHash('sha256').update(text).digest('hex');

/** Write files that this installer makes. A file that the user made or edited stays. */
function writeOwnFiles(files, dry, label) {
  if (collecting) {
    collecting.files.push(...files.map((file) => ({ src: null, ...file })));
    return;
  }
  if (!files.length) return;
  const folder = dirname(files[0].dst);
  if (dry) {
    log(`Would write: ${files.length} ${label} -> ${folder}`);
    return;
  }
  ensureDir(folder);
  let written = 0;
  for (const { dst, content } of files) {
    if (existsLstat(dst)) {
      if (sha256File(dst) === sha256Text(content)) continue;
      if (!isUneditedOldCopy(dst)) {
        log(`  ! kept ${dst}: it is not the file we wrote`);
        continue;
      }
    }
    writeFileSync(dst, content);
    written++;
  }
  log(`  ✓ ${files.length} ${label} -> ${folder}${written ? '' : ' (unchanged)'}`);
}

const MAP_HINT = `The map draws in a terminal of its own. Open a second terminal and run:
  npx --yes --package @youcisla/youcisla-swarm@latest youcisla-swarm-map
  It keeps the names, times and results of steps from the last 10 sessions on this computer.`;
const MAP_TOOLS = { codex: 'codex', cursor: 'cursor', 'gemini-cli': 'gemini' };
const inHome = (path) => join(home(), ...path.replace(/^~\//, '').split('/'));

/** Is this hook one that starts our map for `tool`? Also one that was added by hand. */
const isMapHook = (entry, tool) =>
  new RegExp(`workmap[\\\\/]+(?:[^"]*[\\\\/])?cli\\.js[\\\\"]* hook ${tool}\\b`).test(JSON.stringify(entry));

/**
 * The tool's settings with our hooks in them, or without them. Everything else
 * stays. Null when the file is not plain JSON, so it is never damaged.
 */
function withMapHooks(file, tool, ours) {
  let data = {};
  let text = '';
  // An earlier version put a file of its own here, which did nothing.
  if (existsSync(file) && !isUneditedOldCopy(file)) {
    try {
      text = readFileSync(file, 'utf8');
      data = text.trim() ? JSON.parse(text) : {};
    } catch { return null; }
  }
  const isObject = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);
  if (!isObject(data) || !isObject(data.hooks ?? {})) return null;
  const hooks = { ...data.hooks };
  for (const [event, list] of Object.entries(hooks)) {
    if (!Array.isArray(list)) continue;
    // Only our own command goes. A hook of the user in the same group stays, with its matcher.
    const others = list.flatMap((entry) => {
      if (!isMapHook(entry, tool)) return [entry];
      if (!Array.isArray(entry?.hooks)) return [];
      const left = entry.hooks.filter((hook) => !isMapHook(hook, tool));
      return left.length ? [{ ...entry, hooks: left }] : [];
    });
    if (JSON.stringify(others) === JSON.stringify(list)) continue;
    if (others.length) hooks[event] = others;
    else delete hooks[event];
  }
  for (const [event, list] of Object.entries(ours?.hooks ?? {})) {
    if (hooks[event] !== undefined && !Array.isArray(hooks[event])) return null;
    hooks[event] = [...(hooks[event] ?? []), ...list];
  }
  const next = { ...(ours && 'version' in ours && { version: ours.version }), ...data, hooks };
  if (!Object.keys(hooks).length) delete next.hooks;
  const isEmpty = !ours && Object.keys(next).every((key) => key === 'version');
  const indent = text.match(/^([ \t]+)"/m)?.[1] ?? '  ';
  return { text: isEmpty ? '' : `${JSON.stringify(next, null, indent)}\n`, before: text };
}

/** Put the map in a folder that stays, and let the tool report its steps to it. */
function installMap(name, dry) {
  const tool = MAP_TOOLS[name];
  const from = join(REPO, 'hooks', 'workmap');
  const folder = join(configDir(), 'workmap', tool);
  const files = readdirSync(from).filter((file) => file.endsWith('.js'))
    .map((file) => ({ dst: join(folder, file), content: readFileSync(join(from, file), 'utf8') }));
  files.push({ dst: join(folder, 'package.json'), content: '{ "type": "module" }\n' });
  writeOwnFiles(files, dry, 'files of the work map');

  const file = inHome(TOOLS[tool].file);
  if (collecting) {
    collecting.hooks.push({ file, tool });
    return;
  }
  const next = withMapHooks(file, tool, TOOLS[tool].config(`"${process.execPath}" "${join(folder, 'cli.js')}" hook ${tool}`));
  if (dry) {
    log(next ? `Would add: the hooks of the work map -> ${file}` : `Would leave ${file} alone: it is not plain JSON`);
    return;
  }
  if (!next) {
    log(`  ! left ${file} alone: it is not plain JSON`);
    nextSteps.push(`To add the work map to ${TOOLS[tool].name} yourself, see what to add:`,
      `  "${process.execPath}" "${join(folder, 'cli.js')}" setup ${tool}`);
    return;
  }
  if (next.text !== next.before) {
    ensureDir(dirname(file));
    writeFileSync(file, next.text);
  }
  log(`  ✓ work map -> ${file}`);
  const other = nextSteps.indexOf(MAP_HINT);
  if (other >= 0) nextSteps.splice(other, 1); // once, after the last tool
  nextSteps.push(`Work map for ${TOOLS[tool].name}: ${TOOLS[tool].after}`, MAP_HINT);
}

function removeMapHooks({ file, tool }, dry) {
  if (!existsSync(file)) return;
  if (isUneditedOldCopy(file)) { // from an earlier version
    if (dry) log(`Would remove: ${file}`);
    else rmSync(file);
    return;
  }
  const next = withMapHooks(file, tool, null);
  if (!next) {
    log(`  ! kept ${file}: it is not plain JSON. Remove the lines with "workmap" yourself`);
    return;
  }
  if (!isMapHook(next.before, tool)) return;
  if (dry) {
    log(`Would remove: the hooks of the work map from ${file}`);
    return;
  }
  if (next.text) writeFileSync(file, next.text);
  else rmSync(file);
  log(`  removed the hooks of the work map from ${file}`);
}

/** Everything besides the skills that a tool can use: the agents and the work map. */
function installExtras(name, dry) {
  if (opts.skillsOnly && !collecting) return;
  const format = AGENT_FORMATS[name];
  if (format) {
    writeOwnFiles(agentSources().map((agent) => ({
      dst: join(format.folder(), agent.name + format.ext), content: format.write(agent),
    })), dry, 'agents');
  }
  if (MAP_TOOLS[name]) installMap(name, dry);
}

// ---------- the Claude Code plugin ----------
/**
 * Run Claude Code's own command. Its arguments are fixed words from this file.
 * YOUCISLA_SWARM_CLAUDE names another program, and an empty value means none.
 */
function claude(...words) {
  const program = process.env.YOUCISLA_SWARM_CLAUDE ?? 'claude';
  if (!program) return null;
  // A shell, because npm installs `claude` as a script on Windows.
  const r = spawnSync(`"${program}" ${words.join(' ')}`, {
    shell: true, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'], timeout: 300_000, windowsHide: true,
  });
  return { ok: r.status === 0, text: `${r.stdout ?? ''}${r.stderr ?? ''}`.trim(), out: r.stdout ?? '' };
}

/** A list that Claude Code prints as JSON, or null when it cannot. */
function claudeList(...words) {
  const r = claude('plugin', ...words, 'list', '--json');
  try {
    const list = r?.ok ? JSON.parse(r.out.slice(r.out.indexOf('['))) : null;
    return Array.isArray(list) ? list : null;
  } catch {
    return null;
  }
}

/** The installed plugin's version, read from Claude Code's record, or null. */
function pluginVersion() {
  try {
    const folder = process.env.CLAUDE_CONFIG_DIR || join(home(), '.claude');
    const { plugins } = JSON.parse(readFileSync(join(folder, 'plugins', 'installed_plugins.json'), 'utf8'));
    return plugins[PLUGIN]?.[0]?.version ?? null;
  } catch {
    return null;
  }
}

/** Is this the project's own address, under its new or its old name? */
function isOurSource(market) {
  return /(^|[/:])youcisla\/(youcisla-swarm|agent-foundry)(\.git)?\/?$/i.test(market.repo ?? market.url ?? '');
}

/**
 * Install the plugin, or update it, whatever is there: nothing, an older version,
 * the plugin under its old name, or only the copied skills. Null without a Claude
 * Code command that knows plugins.
 */
function installPlugin(dry) {
  const plugins = claudeList();
  const markets = plugins && claudeList('marketplace');
  if (!markets) return null;
  const mine = (id) => plugins.find((one) => one.id === id && one.scope === 'user');
  const market = markets.find((one) => one.name === MARKETPLACE);
  const [current, old] = [mine(PLUGIN), mine(OLD_PLUGIN)];
  const steps = [];
  if (!market) steps.push(['marketplace', 'add', PLUGIN_SOURCE]);
  else if (isOurSource(market)) steps.push(['marketplace', 'update', MARKETPLACE]);
  else log(`  the marketplace ${MARKETPLACE} comes from ${market.path ?? market.url ?? market.repo ?? 'another place'}, and stays so`);
  steps.push([current ? 'update' : 'install', PLUGIN]);
  if (current && !current.enabled) steps.push(['enable', PLUGIN]);
  for (const step of steps) {
    if (dry) {
      log(`Would run: claude plugin ${step.join(' ')}`);
      continue;
    }
    vlog(`claude plugin ${step.join(' ')}`);
    const r = claude('plugin', ...step);
    if (!r.ok) {
      err(`claude plugin ${step.join(' ')} failed:`);
      err(`  ${r.text.split('\n').at(-1)}`);
      err('  To copy only the skills instead, add --skills-only.');
      return false;
    }
  }
  const skills = join(home(), '.claude', 'skills');
  if (dry) {
    if (old) log(`Would remove the plugin under its old name, ${OLD_PLUGIN}`);
    if (hasMarker(skills)) log(`Would remove the copied skills from ${skills}, because the plugin has them`);
    return true;
  }
  const after = claudeList() ?? [];
  const now = after.find((one) => one.id === PLUGIN && one.scope === 'user');
  if (!now?.enabled) {
    err('Claude Code does not list the plugin as enabled. Look at: claude plugin list');
    return false;
  }
  const change = !current ? 'installed' : current.version === now.version ? 'already up to date' : `updated from ${current.version}`;
  log(`  ✓ plugin ${change}: version ${now.version}, with the skills, the agents and the work map`);
  // Last, so that a failed install leaves the old plugin in place. Claude Code may
  // have replaced it by itself when the marketplace was updated.
  if (old) {
    const isLeft = after.some((one) => one.id === OLD_PLUGIN && one.scope === 'user');
    const isGone = !isLeft || claude('plugin', 'uninstall', OLD_PLUGIN, '--keep-data').ok;
    log(isGone ? '  ✓ removed the plugin under its old name' : `  ! the old plugin is still there. To remove it: claude plugin uninstall ${OLD_PLUGIN}`);
  }
  // With both, Claude Code would list every skill twice. Edited copies stay.
  if (hasMarker(skills)) removeSkills(skills, false);
  nextSteps.push('In Claude Code, start a new session. The work map opens by itself when there is room,',
    'and /work-map opens or closes it.');
  return true;
}

/** Said when Claude Code gets only the skills. */
function mentionPlugin(ok, dry) {
  if (ok && !dry && !collecting) {
    nextSteps.push('These are only the skills. The plugin also has the agents and the live work map.',
      'To get it, type in Claude Code, one at a time:',
      `  /plugin marketplace add ${PLUGIN_SOURCE}`, `  /plugin install ${PLUGIN}`,
      'Then remove these skills again with --harness=claude-code --uninstall.');
  }
  return ok;
}

// ---------- harness installers ----------
// Status values:
//   'tested'      — scripts/test-install.js installs 54 skills at the documented
//                   root and asserts the marker; the indexer smoke-test.py is
//                   additionally executed for claude-code, codex and cursor when
//                   a Python interpreter is available (see docs/harness-compatibility.md).
//   'coming-soon' — adapter not yet implemented (refuses to install, prints note)
const HARNESSES = {
  'claude-code': {
    label: 'Claude Code',
    status: 'tested',
    install: (dry) => {
      // Claude Code scans only direct children of ~/.claude/skills.
      const root = join(home(), '.claude', 'skills');
      const done = collecting || opts.skillsOnly ? null : installPlugin(dry);
      if (done !== null) return done;
      return mentionPlugin(installSkills(root, dry, { label: 'Claude Code' }), dry);
    },
  },
  'claude-project': {
    label: 'Claude Code (project-local)',
    status: 'tested',
    install: (dry) => {
      const root = join(process.cwd(), '.claude', 'skills');
      return installSkills(root, dry, { label: 'this project' });
    },
  },
  'codex': {
    label: 'Codex CLI',
    status: 'tested',
    install: (dry) => {
      // Current Codex scans .agents/skills at every repo level plus
      // $HOME/.agents/skills. ~/.codex/skills is legacy.
      const ok = installSkills(SHARED_SKILLS(), dry, { label: 'Codex' });
      return copyFileIfMissing(join(REPO, '.codex', 'AGENTS.md'),
                               join(home(), '.codex', 'AGENTS.md'), dry) && ok;
    },
  },
  'cursor': {
    label: 'Cursor',
    status: 'tested',
    install: (dry) => {
      const root = join(home(), '.cursor', 'skills');
      let ok = installSkills(root, dry, { label: 'Cursor' });
      ok = copyFiles(join(REPO, '.cursor', 'rules'), join(home(), '.cursor', 'rules'),
                     dry, { ext: '.mdc', label: 'Cursor rule(s)' }) && ok;
      if (!dry) {
        retireOldFile(join(home(), '.cursor', 'rules', 'agent-foundry-orchestrator.mdc'));
        retireOldFile(join(home(), '.cursor', 'rules', 'agent-foundry-skills.mdc'));
      }
      if (!dry) log('Cursor: restart to pick up skills, rules, and hooks.');
      return ok;
    },
  },
  'hermes': {
    label: 'Hermes',
    status: 'tested',
    install: (dry) => {
      // Hermes scans category folders under ~/.hermes/skills.
      const root = join(hermesRoot(), 'skills');
      const ok = installSkills(root, dry, { group: 'youcisla-swarm', label: 'Hermes' });
      return (dry || retireOldSkills(join(root, LEGACY_NAME))) && ok;
    },
  },
  'gemini-cli': {
    label: 'Gemini CLI / Antigravity CLI',
    status: 'tested',
    install: (dry) => {
      const gemini = join(home(), '.gemini');
      let ok = installSkills(join(gemini, 'skills'), dry, { label: 'Gemini CLI' });

      // Gemini CLI ignores an extension that another program wrote into its
      // extensions folder. Prepare one for its own install command instead.
      // It holds only the context file: the skills load from ~/.gemini/skills.
      const source = GEMINI_EXTENSION();
      if (collecting) {
        collecting.files.push(
          { src: null, dst: join(source, 'gemini-extension.json') },
          { src: join(REPO, '.gemini', 'AGENTS.md'), dst: join(source, 'GEMINI.md') });
      } else if (dry) {
        log(`Would prepare Gemini extension: ${source}`);
      } else {
        ensureDir(source);
        writeFileSync(join(source, 'gemini-extension.json'), JSON.stringify({
          name: 'youcisla-swarm',
          version: pkgVersion(),
          description: 'Instructions for the Youcisla Swarm agent skills.',
          contextFileName: 'GEMINI.md',
        }, null, 2) + '\n');
        copyFileSync(join(REPO, '.gemini', 'AGENTS.md'), join(source, 'GEMINI.md'));
        const installed = join(gemini, 'extensions', 'youcisla-swarm');
        retireWrittenExtension(installed);
        log(`  ✓ prepared ${source}`);
        if (existsLstat(join(installed, GEMINI_INSTALL_RECORD))) {
          nextSteps.push('To update the instructions in Gemini CLI, run:',
                         '  gemini extensions update youcisla-swarm');
        } else {
          nextSteps.push('To add the instructions to Gemini CLI too, run:',
                         `  gemini extensions install "${source}"`);
        }
      }
      const oldExt = join(gemini, 'extensions', LEGACY_NAME);
      if (!dry && existsSync(oldExt)) {
        ok = retireOldSkills(oldExt) && retireOldSkills(join(oldExt, 'skills')) && ok;
        // The installer rewrote both files on every run, so they are its own.
        if (!existsSync(join(oldExt, 'skills'))) {
          rmIfExists(join(oldExt, 'gemini-extension.json'));
          retireOldFile(join(oldExt, 'GEMINI.md'));
          removeIfEmpty(oldExt);
        }
      }
      return ok;
    },
  },
  'opencode': {
    label: 'OpenCode',
    status: 'tested',
    install: (dry) => {
      const cfg = join(home(), '.config', 'opencode');
      let ok = installSkills(join(cfg, 'skills'), dry, { label: 'OpenCode' });
      ok = copyFiles(join(REPO, '.opencode', 'instructions'),
                     join(cfg, 'youcisla-swarm', 'instructions'), dry,
                     { ext: '.md', label: 'OpenCode instruction(s)' }) && ok;
      if (!dry) {
        const old = join(cfg, LEGACY_NAME);
        retireOldFile(join(old, 'instructions', 'PLAN.md'));
        retireOldFile(join(old, 'instructions', 'VERIFY.md'));
        removeIfEmpty(join(old, 'instructions'));
        removeIfEmpty(old);
      }
      if (!dry) {
        log('');
        log('Optional: merge agents/commands into your opencode.json:');
        log(`  ${join(REPO, '.opencode', 'opencode.json')}`);
        log(`  ${join(cfg, 'opencode.json')}`);
      }
      return ok;
    },
  },
  'antigravity': {
    label: 'Antigravity (App / IDE / CLI)',
    status: 'tested',
    install: (dry) => {
      // The app, the IDE and the CLI all read ~/.gemini/config. Workspace
      // .agents/skills is intentionally not touched.
      const roots = [
        join(home(), '.gemini', 'config', 'skills'),
        SHARED_SKILLS(),
      ];
      let ok = true;
      for (const root of roots) {
        ok = installSkills(root, dry, { label: 'Antigravity' }) && ok;
      }
      ok = copyFiles(join(REPO, '.antigravity', 'rules'),
                     join(home(), '.gemini', 'config', 'rules'), dry,
                     { ext: '.md', label: 'Antigravity rule(s)' }) && ok;
      if (!dry) {
        // Antigravity CLI moves its old folder to ~/.gemini/config and cannot
        // when both exist, so take back what earlier versions put there.
        const old = join(home(), '.gemini', 'antigravity-cli');
        retireOldSkills(join(old, 'skills'), MANAGED_MARKER);
        retireOldFile(join(old, 'rules', 'youcisla-swarm.md'));
        for (const product of ['config', 'antigravity-cli']) {
          retireOldFile(join(home(), '.gemini', product, 'rules', 'agent-foundry.md'));
        }
        removeIfEmpty(join(old, 'rules'));
      }
      return ok;
    },
  },
  'codebuddy': {
    label: 'CodeBuddy',
    status: 'tested',
    install: (dry) => {
      const cfg = join(home(), '.codebuddy');
      let ok = installSkills(join(cfg, 'skills'), dry, { label: 'CodeBuddy' });
      ok = copyFiles(join(REPO, '.codebuddy', 'commands'), join(cfg, 'commands'), dry,
                     { ext: '.md', label: 'CodeBuddy command(s)' }) && ok;
      return ok;
    },
  },
  'joycode': {
    label: 'JoyCode',
    status: 'tested',
    install: (dry) => {
      const cfg = join(home(), '.joycode');
      let ok = installSkills(join(cfg, 'skills'), dry, { label: 'JoyCode' });
      ok = copyFiles(join(REPO, '.joycode', 'commands'), join(cfg, 'commands'), dry,
                     { ext: '.md', label: 'JoyCode command(s)' }) && ok;
      return ok;
    },
  },
  'qwen': {
    label: 'Qwen Code',
    status: 'tested',
    install: (dry) => installSkills(join(home(), '.qwen', 'skills'), dry,
                                     { label: 'Qwen Code' }),
  },
  'kimi': {
    label: 'Kimi CLI',
    status: 'tested',
    install: (dry) => {
      const ok = installSkills(join(kimiRoot(), 'skills'), dry, { label: 'Kimi' });
      installSkills(SHARED_SKILLS(), dry, { label: 'cross-tool agents' });
      return ok;
    },
  },
  'openclaw': {
    label: 'OpenClaw',
    status: 'tested',
    install: (dry) => {
      const ok = installSkills(join(home(), '.openclaw', 'skills'), dry,
                               { group: 'youcisla-swarm', label: 'OpenClaw' });
      installSkills(SHARED_SKILLS(), dry, { label: 'cross-tool agents' });
      return (dry || retireOldSkills(join(home(), '.openclaw', 'skills', LEGACY_NAME))) && ok;
    },
  },
  'zed': {
    label: 'Zed',
    status: 'tested',
    install: (dry) => {
      // Zed loads skills only from ~/.agents/skills (global) and
      // .agents/skills (project). Nesting is explicitly unsupported.
      const ok = installSkills(SHARED_SKILLS(), dry, { label: 'Zed' });
      if (!dry) {
        log('');
        log(`Zed personal instructions: ${join(zedConfigRoot(), 'AGENTS.md')}`);
        log('Project instructions: AGENTS.md or .rules');
      }
      return ok;
    },
  },
};

// ---------- status, uninstall and rollback ----------
const configDir = () => dirname(INDEX_SKILLS());
const statePath = () => join(configDir(), 'install-state.json');

// Which tools use a shared folder, and the hash of every file that was copied.
// The skills themselves are recorded by the marker inside each folder.
function readState() {
  let data = null;
  try { data = JSON.parse(readFileSync(statePath(), 'utf8')); } catch { /* none yet */ }
  const part = (name) => (data && typeof data[name] === 'object' && data[name]) || {};
  return { roots: { ...part('roots') }, files: { ...part('files') } };
}

function updateState(change) {
  ensureDir(configDir());
  return withTargetLock(configDir(), () => {
    const state = readState();
    change(state);
    if (Object.keys(state.roots).length || Object.keys(state.files).length) {
      writeFileSync(statePath(), JSON.stringify(state, null, 2) + '\n');
    } else {
      rmIfExists(statePath());
    }
    return true;
  });
}

/** The folders and files that one harness installer uses. */
function pathsOf(name) {
  collecting = { roots: [], files: [], hooks: [] };
  try {
    HARNESSES[name].install(true);
    installExtras(name, true);
    return collecting;
  } finally {
    collecting = null;
  }
}

function hasMarker(root) {
  return existsLstat(markerPath(root));
}

// The home folder can be reached through a link, as temporary folders on macOS.
function inHomeFolder() {
  try { return realpathSync(process.cwd()) === realpathSync(home()); } catch { return false; }
}

// `claude-project` depends on the current folder, so its record names it.
function userKey(name) {
  if (name !== 'claude-project') return name;
  // In the home folder, both are the same place.
  if (inHomeFolder()) return 'claude-code';
  return `${name}:${process.cwd()}`;
}

function recordInstall(name) {
  const { roots, files } = pathsOf(name);
  return updateState((state) => {
    for (const root of [...roots, INDEX_SKILLS()]) {
      const users = Array.isArray(state.roots[root]) ? state.roots[root] : [];
      state.roots[root] = [...new Set([...users, userKey(name)])];
    }
    for (const { src, dst, content } of files) {
      const isOurs = src ? sameFileContent(src, dst)
        : content !== undefined && existsSync(dst) && sha256File(dst) === sha256Text(content);
      if (isOurs) state.files[dst] = sha256File(dst);
    }
  });
}

/**
 * Other tools that still need `root`. Installs from before the record existed
 * count when the tool also has a folder of its own with our marker in it.
 */
function otherUsers(root, leaving) {
  const recorded = readState().roots[root];
  const users = new Set();
  for (const key of Array.isArray(recorded) ? recorded : []) {
    const [name, ...rest] = String(key).split(':');
    if (leaving.has(key)) continue;
    if (rest.length) {
      if (hasMarker(join(rest.join(':'), '.claude', 'skills'))) users.add(key);
    } else if (HARNESSES[name] && hasMarker(pathsOf(name).roots[0])) {
      users.add(name);
    }
  }
  for (const name of Object.keys(HARNESSES)) {
    if (name === 'claude-project' || leaving.has(name) || users.has(name)) continue;
    const { roots } = pathsOf(name);
    if (root !== INDEX_SKILLS() && !roots.includes(root)) continue;
    if (roots[0] !== root && roots[0] !== SHARED_SKILLS() && hasMarker(roots[0])) users.add(name);
  }
  // An older install did not record who uses the shared folder, so assume one.
  const shared = SHARED_SKILLS();
  if (root === INDEX_SKILLS() && !users.size && hasMarker(shared)
      && !Object.keys(HARNESSES).some((name) => leaving.has(name) && pathsOf(name).roots.includes(shared))) {
    users.add('codex');
  }
  return [...users];
}

/** Every tool this installer has set up, for this user and this folder. */
function installedHarnesses() {
  const shared = readState().roots[SHARED_SKILLS()];
  const names = Object.keys(HARNESSES).filter((name) => {
    const root = pathsOf(name).roots[0];
    if (!hasMarker(root)) return false;
    if (name === 'claude-project') return !inHomeFolder();
    return root !== SHARED_SKILLS() || (Array.isArray(shared) && shared.includes(name));
  });
  // An older install left no record of who uses the shared folder.
  if (hasMarker(SHARED_SKILLS()) && !names.some((name) => pathsOf(name).roots.includes(SHARED_SKILLS()))) {
    names.push('codex');
  }
  return names;
}

// A link is ours only while it still points at the skills of the package that made it.
function isOurLink(path, repo) {
  try {
    const plain = (p) => resolve(p.replace(/^\\\\\?\\/, ''));
    const target = plain(resolve(dirname(path), readlinkSync(path)));
    return [repo, REPO].some((base) => base && target.startsWith(join(plain(base), 'skills') + sep));
  } catch {
    return false;
  }
}

/** Remove our skill `name` from `target`. Returns 'gone', 'kept' or 'failed'. */
function takeOut(target, name, managed) {
  const path = join(target, name);
  const st = lstatOrNull(path);
  if (st?.isSymbolicLink() && !isOurLink(path, managed.data?.repo)) {
    log(`  ! kept ${path}: it links to something else now`);
    return 'kept';
  }
  const result = removeOwnedEntry(target, name, managed.entryMap.get(name));
  if (result.removed) return 'gone';
  return result.preserved ? 'kept' : 'failed';
}

function removeSkills(target, dry) {
  if (!hasMarker(target)) return true;
  let count;
  try {
    count = readManaged(target).skills.length;
  } catch (e) {
    if (!(e instanceof MarkerError)) throw e;
    markerGuidance(target, e.message);
    return false;
  }
  if (dry) {
    log(`Would remove ${count} skills from ${target} (edited ones stay)`);
    return true;
  }
  const ok = withTargetLock(target, () => {
    const managed = readManaged(target);
    const results = new Map(managed.skills.map((name) => [name, takeOut(target, name, managed)]));
    const by = (state) => managed.skills.filter((name) => results.get(name) === state);
    const failed = by('failed');
    if (failed.length) {
      // Keep the record of what is left, so that a second run can finish.
      writeFileSync(join(target, MANAGED_MARKER), JSON.stringify({
        ...managed.data,
        skills: failed,
        entries: managed.entries.filter((entry) => failed.includes(entry.name)),
      }, null, 2) + '\n');
    } else {
      for (const marker of [MANAGED_MARKER, LEGACY_MARKER]) {
        rmIfExists(join(target, marker));
        rmIfExists(join(target, `${marker}.sig`));
      }
      rmIfExists(previousDir(target));
    }
    const kept = by('kept').length;
    log(`  removed ${by('gone').length} skills from ${target}${kept ? `, kept ${kept} that you changed` : ''}`);
    return failed.length === 0;
  });
  if (ok) removeIfEmpty(target);
  return ok;
}

function isOurFile({ src, dst, content }) {
  if (!lstatOrNull(dst)?.isFile()) return false;
  if ((src && sameFileContent(src, dst)) || isUneditedOldCopy(dst)) return true;
  if (content !== undefined) return sha256File(dst) === sha256Text(content);
  if (src) return false;
  // The Gemini extension file is written, not copied, and holds the version.
  try {
    const data = JSON.parse(readFileSync(dst, 'utf8'));
    return data.name === 'youcisla-swarm'
      && Object.keys(data).sort().join() === 'contextFileName,description,name,version';
  } catch { return false; }
}

function uninstall(names, dry) {
  const leaving = new Set(names.map(userKey));
  const index = INDEX_SKILLS();
  const removed = new Set();
  let ok = true;
  for (const name of names) {
    log(`${HARNESSES[name].label}:`);
    const { roots, files, hooks } = pathsOf(name);
    for (const hook of hooks) removeMapHooks(hook, dry);
    for (const root of roots) {
      if (removed.has(root)) continue;
      const others = otherUsers(root, leaving);
      if (others.length) {
        log(`  kept ${root}: also used by ${others.join(', ')}`);
        continue;
      }
      removed.add(root);
      ok = removeSkills(root, dry) && ok;
      if (!dry && basename(root) === 'youcisla-swarm') {
        ok = retireOldSkills(join(dirname(root), LEGACY_NAME)) && ok;
      }
    }
    for (const file of files) {
      if (!existsLstat(file.dst)) continue;
      if (!isOurFile(file)) {
        log(`  ! kept ${file.dst}: it is not the file we wrote`);
      } else if (dry) {
        log(`Would remove: ${file.dst}`);
      } else {
        rmSync(file.dst);
        log(`  removed ${file.dst}`);
        removeIfEmpty(dirname(file.dst));
        if (['youcisla-swarm', 'workmap'].includes(basename(dirname(dirname(file.dst))))) {
          removeIfEmpty(dirname(dirname(file.dst)));
        }
      }
    }
    if (name === 'gemini-cli'
        && existsLstat(join(home(), '.gemini', 'extensions', 'youcisla-swarm', GEMINI_INSTALL_RECORD))) {
      nextSteps.push('Gemini CLI added the instructions itself. To remove them, run:',
                     '  gemini extensions uninstall youcisla-swarm');
    }
  }
  // While dry, the other markers still exist, so say it instead of guessing.
  const others = otherUsers(index, leaving);
  if (!others.length) {
    log('Youcisla Swarm CLI index:');
    ok = removeSkills(index, dry) && ok;
  }
  if (!dry) {
    updateState((state) => {
      for (const root of Object.keys(state.roots)) {
        const users = Array.isArray(state.roots[root]) ? state.roots[root] : [];
        const left = hasMarker(root) ? users.filter((key) => !leaving.has(key)) : [];
        if (left.length) state.roots[root] = left;
        else delete state.roots[root];
      }
      for (const dst of Object.keys(state.files)) {
        if (!existsLstat(dst)) delete state.files[dst];
      }
    });
    removeIfEmpty(join(configDir(), 'previous-install'));
    removeIfEmpty(configDir());
    if (!others.length && existsLstat(configDir())) {
      nextSteps.push(`Your settings and history are still in ${configDir()}`,
                     'Delete that folder yourself if you do not need them.');
    }
  }
  return ok;
}

// ---------- going back one version ----------
function previousDir(target) {
  const id = createHash('sha256').update(resolve(target)).digest('hex').slice(0, 16);
  return join(configDir(), 'previous-install', id);
}

function sameInstall(previous, sources) {
  const names = sources.map((src) => basename(src));
  if (previous.skills.length !== names.length
      || !names.every((name) => previous.skills.includes(name))) return false;
  if (previous.data.mode !== (opts.copy ? 'copy' : 'link')) return false;
  if (!opts.copy) return previous.data.repo === REPO;
  return sources.every((src) => {
    const files = previous.entryMap.get(basename(src))?.files;
    return files && inventoryMatches(treeInventory(src), files);
  });
}

/**
 * Keep the skills an update is about to replace, so `--rollback` can put them
 * back. Only the last different version is kept. Skills the user edited are
 * never replaced, so they are not part of it.
 */
function savePrevious(target, previous, sources) {
  if (!previous.data || !previous.skills.length || sameInstall(previous, sources)) return;
  const dir = previousDir(target);
  const fresh = `${dir}.new`;
  try {
    rmIfExists(fresh);
    ensureDir(join(fresh, 'skills'));
    const links = {};
    const copies = [];
    for (const name of previous.skills) {
      const path = join(target, name);
      const st = lstatOrNull(path);
      if (st?.isSymbolicLink()) {
        if (isOurLink(path, previous.data.repo)) links[name] = readlinkSync(path);
        continue;
      }
      const files = previous.entryMap.get(name)?.files;
      if (!st?.isDirectory() || !files || !inventoryMatches(treeInventory(path), files)) continue;
      cpSync(path, join(fresh, 'skills', name), { recursive: true, verbatimSymlinks: true });
      copies.push(name);
    }
    writeFileSync(join(fresh, 'previous.json'), JSON.stringify({
      target, marker: previous.data, links, copies,
    }, null, 2) + '\n');
    rmIfExists(dir);
    renameSync(fresh, dir);
  } catch (e) {
    rmIfExists(fresh);
    log(`  ! could not keep the previous version for --rollback: ${e.message}`);
  }
}

function readPrevious(target) {
  const dir = previousDir(target);
  try {
    const saved = JSON.parse(readFileSync(join(dir, 'previous.json'), 'utf8'));
    const names = [...Object.keys(saved.links), ...saved.copies];
    if (!names.every(isValidSkillId) || resolve(saved.target) !== resolve(target)) return null;
    return { dir, names, ...saved };
  } catch {
    return null;
  }
}

function restorePrevious(target, saved, dry) {
  const version = saved.marker.version || 'the version before it';
  const missing = Object.entries(saved.links)
    .filter(([name, link]) => !existsSync(resolve(target, link)) || !isValidSkillId(name));
  if (missing.length) {
    err(`cannot go back in ${target}: ${missing[0][1]} no longer exists`);
    return false;
  }
  if (dry) {
    log(`Would put back ${saved.names.length} skills from ${version} -> ${target}`);
    return true;
  }
  return withTargetLock(target, () => {
    const now = readManaged(target);
    for (const name of now.skills) {
      if (takeOut(target, name, now) === 'failed') return false;
    }
    const restored = [];
    for (const name of saved.names) {
      const dst = join(target, name);
      if (existsLstat(dst)) {
        log(`  ! skipped ${name}: ${dst} is yours`);
        continue;
      }
      if (saved.links[name]) {
        symlinkSync(saved.links[name], dst, platform() === 'win32' ? 'junction' : 'dir');
      } else {
        cpSync(join(saved.dir, 'skills', name), dst, { recursive: true, verbatimSymlinks: true });
      }
      restored.push(name);
    }
    writeFileSync(join(target, MANAGED_MARKER), JSON.stringify({
      ...saved.marker,
      skills: restored,
      entries: (saved.marker.entries || []).filter((entry) => restored.includes(entry.name)),
    }, null, 2) + '\n');
    rmIfExists(join(target, `${MANAGED_MARKER}.sig`));
    rmIfExists(saved.dir);
    log(`  put back ${restored.length} skills from ${version} -> ${target}`);
    return true;
  });
}

function rollback(names, dry) {
  const roots = new Set([...names.flatMap((name) => pathsOf(name).roots), INDEX_SKILLS()]);
  const found = [...roots].map((root) => [root, readPrevious(root)]).filter(([, saved]) => saved);
  if (!found.length) {
    err('there is no earlier version to go back to. Use --uninstall to remove the skills.');
    return false;
  }
  let ok = true;
  for (const [root, saved] of found) ok = restorePrevious(root, saved, dry) && ok;
  if (!dry) removeIfEmpty(join(configDir(), 'previous-install'));
  return ok;
}

// ---------- status ----------
function statusRows() {
  const installed = installedHarnesses();
  const detected = detectHarnesses();
  return Object.entries(HARNESSES).map(([name, { label }]) => {
    const { roots } = pathsOf(name);
    const row = {
      harness: name,
      label,
      detected: detected.includes(name),
      installed: installed.includes(name),
      roots,
      version: null,
      skills: 0,
      can_roll_back: false,
      plugin: name === 'claude-code' ? pluginVersion() : null,
    };
    if (!row.installed) return row;
    try {
      const managed = readManaged(roots[0]);
      row.version = managed.data?.version || null;
      row.skills = managed.skills.length;
    } catch (e) {
      row.problem = e.message;
    }
    row.can_roll_back = roots.some((root) => readPrevious(root) !== null);
    return row;
  });
}

function printStatus() {
  const rows = statusRows();
  if (opts.json) {
    log(JSON.stringify({ package_version: pkgVersion(), tools: rows }, null, 2));
    return;
  }
  for (const row of rows.filter((r) => r.installed)) {
    const version = row.version ? `version ${row.version}` : 'version not recorded';
    log(`${row.label}: ${row.problem || `${row.skills} skills, ${version}`}`);
    log(`  ${row.roots.join(', ')}${row.can_roll_back ? '\n  --rollback can put the previous version back' : ''}`);
  }
  for (const row of rows.filter((r) => r.plugin)) log(`${row.label}: plugin, version ${row.plugin}`);
  if (!rows.some((r) => r.installed || r.plugin)) log('Nothing is installed.');
  const waiting = rows.filter((r) => r.detected && !r.installed && !r.plugin).map((r) => r.harness);
  if (waiting.length) log(`Found on this computer, not set up: ${waiting.join(', ')}`);
  log(`This package is version ${pkgVersion()}.`);
}


// ---------- CLI parsing ----------
const args = process.argv.slice(2);
const opts = {
  harness: null,
  all: false,
  action: 'install',
  dryRun: false,
  manual: false,
  list: false,
  json: false,
  verbose: false,
  force: false,
  copy: false,
  skillsOnly: false,
};
for (const a of args) {
  if (a === '--dry-run')           opts.dryRun = true;
  else if (a === '--manual')        opts.manual = true;
  else if (a === '--list')          opts.list = true;
  else if (a === '--all')           opts.all = true;
  else if (['--status', '--uninstall', '--rollback'].includes(a)) {
    if (opts.action !== 'install') { console.error(`Use only one of --${opts.action} and ${a}`); process.exit(2); }
    opts.action = a.slice(2);
  }
  else if (a === '--json')          opts.json = true;
  else if (a === '--copy')          opts.copy = true;
  else if (a === '--skills-only')   opts.skillsOnly = true;
  else if (a === '--verbose' || a === '-v') opts.verbose = true;
  else if (a === '--force' || a === '-f') opts.force = true;
  else if (a.startsWith('--harness=')) opts.harness = a.slice('--harness='.length);
  else if (a === '--help' || a === '-h') { printHelp(); process.exit(0); }
  else { console.error(`Unknown arg: ${a}`); printHelp(); process.exit(2); }
}

if (!opts.copy && runsFromPackageCache(REPO)) opts.copy = true;

// ---------- main ----------
function printHelp() {
  const STATUS_BADGE = { 'tested': '✓', 'coming-soon': '○' };
  const list = Object.entries(HARNESSES)
    .map(([k, v]) => `  ${k.padEnd(16)} ${STATUS_BADGE[v.status] || ' '} ${v.label}`)
    .join('\n');
  console.log(`Youcisla Swarm installer

Usage:
  node scripts/install.js                          auto-detect harness
  node scripts/install.js --harness=<name>          explicit target
  node scripts/install.js --all                     every tool found on this computer
  node scripts/install.js --harness=<name> --dry-run
  node scripts/install.js --status                  show what is installed
  node scripts/install.js --uninstall               remove it again
  node scripts/install.js --rollback                put the previous version back
  node scripts/install.js --manual                  show manual instructions
  node scripts/install.js --list                    list supported targets

Options:
  --harness=<name>    Target harness (see list)
  --all               Install for every tool found, or uninstall or roll back
                      every tool that is set up
  --dry-run           Show what would happen
  --status            Show the installed version for each tool (--json for scripts)
  --uninstall         Remove the skills and files this installer wrote. Files
                      you made or edited stay
  --rollback          Undo the last update. Only the last version is kept
  --manual            Print manual install instructions
  --list              List supported targets
  --copy              Copy skills instead of linking (portable, no live updates);
                      always on when run through npx or another package cache
  --skills-only       Install the skills only, without the agents and the work map
  --force, -f         Legacy; managed entries are always refreshed
  --verbose, -v       Verbose output
  --help, -h          Show this help

Targets (✓ tested):
${list}
`);
}

if (opts.list) { printHelp(); process.exit(0); }

if (opts.manual) {
  console.log('Manual install instructions:');
  console.log('');
  console.log('  1. Pick a target from the list (run with --list)');
  console.log('  2. Put each skill directory in the harness\'s skills root:');
  console.log(`       ${REPO}/skills/core/<skill> -> <root>/<skill>`);
  console.log(`       ${REPO}/skills/optional/<skill> -> <root>/<skill>`);
  console.log('     Do not nest a parent folder: most harnesses scan direct children only.');
  console.log('  3. Restart the harness');
  console.log('');
  console.log('  Example for Claude Code:');
  console.log(`    for d in "${REPO}"/skills/*/*; do ln -s "$d" "${home()}/.claude/skills/$(basename "$d")"; done`);
  process.exit(0);
}

if (opts.action === 'status') { printStatus(); process.exit(0); }

if (opts.harness && !Object.hasOwn(HARNESSES, opts.harness)) {
  err(`Unknown harness: ${opts.harness}`);
  console.log('Use --list to see supported targets');
  process.exit(1);
}

/** The tools this run works on. Ends the run when that is not clear. */
function chooseHarnesses() {
  if (opts.harness) return [opts.harness];
  if (opts.action === 'install') {
    const found = detectHarnesses();
    if (!found.length) {
      err('No harness detected. Pass --harness=<name> or use --list');
      process.exit(1);
    }
    if (!opts.all && found.length > 1) {
      nextSteps.push(`Also found: ${found.slice(1).join(', ')}. Use --all to set up every tool.`);
    }
    return opts.all ? found : found.slice(0, 1);
  }
  const installed = installedHarnesses();
  if (!installed.length) {
    log(pluginVersion() ? `Only the Claude Code plugin is installed. To remove it: claude plugin uninstall ${PLUGIN}` : 'Nothing is installed.');
    process.exit(0);
  }
  if (installed.length > 1 && !opts.all) {
    err(`Installed for: ${installed.join(', ')}. Pass --harness=<name>, or --all for all of them.`);
    process.exit(1);
  }
  return installed;
}

function install(names, dry) {
  let done = true;
  for (const name of names) {
    if (names.length > 1) log(`${HARNESSES[name].label}:`);
    done = HARNESSES[name].install(dry) && done;
    installExtras(name, dry);
    if (!dry) done = recordInstall(name) && done;
  }
  if (done && dry) {
    log(`Would ${opts.copy ? 'copy' : 'link'} ${skillSources().length} skills -> ${INDEX_SKILLS()} (CLI index)`);
  }
  if (done && !dry) {
    done = installSkills(INDEX_SKILLS(), false, { label: 'Youcisla Swarm CLI index' });
  }
  return done;
}

const targets = chooseHarnesses();
log(`Youcisla Swarm installer — ${osKind()} ${arch()}`);
log(`Target: ${targets.map((name) => `${name} (${HARNESSES[name].label})`).join(', ')}`);
log(`Repo:   ${REPO}`);
log(`Mode:   ${opts.action}${opts.dryRun ? ' (dry-run)' : ''}`);
log('');

let ok = false;
try {
  ok = { install, uninstall, rollback }[opts.action](targets, opts.dryRun);
} catch (e) {
  // A filesystem error must become an actionable failure, not a stack trace.
  err(`${opts.action} failed: ${e.message}`);
}

if (ok && !opts.dryRun) {
  log('');
  log(opts.action === 'install'
    ? 'Done. Restart your harness so it picks up the new skills.'
    : 'Done. Restart your harness so it notices the change.');
  for (const line of nextSteps) log(line);
}

if (!ok) err(`${opts.action} incomplete; review the messages above and re-run.`);
process.exitCode = ok ? 0 : 1;
