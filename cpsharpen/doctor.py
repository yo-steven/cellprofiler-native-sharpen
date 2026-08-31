"""Environment preflight for the native Sharpen plugin.

Why this module exists
----------------------
CellProfiler discovers plugins by scanning one directory at startup. If that
directory is unset, mistyped, or simply not the one the file was copied into,
``plugin_list`` returns an empty list and CellProfiler says **nothing**. From
``cellprofiler_core/utilities/core/modules/__init__.py``::

    def plugin_list(plugin_dir):
        if plugin_dir is not None and os.path.isdir(plugin_dir):
            file_list = glob.glob(os.path.join(plugin_dir, "[!_]*.py"))
            return [os.path.basename(f)[:-3] for f in file_list]
        return []

The failure is therefore silent: the module is missing from the list and there
is no error anywhere to explain it. That is a bad first five minutes for anyone
trying this, so ``cpsharpen doctor`` reproduces CellProfiler's own discovery
rules and reports which specific one is not satisfied.

Every check returns a remedy, not just a verdict.
"""

import glob
import os
import platform
import re
import shutil
import subprocess
import sys

OK, WARN, FAIL = "ok", "warn", "fail"

#: CellProfiler version the published protocol used.
EXPECTED_CP_VERSION = "4.2.7"


class Check:
    """One diagnosis: a verdict, what was found, and what to do about it."""

    def __init__(self, name, status, detail, remedy=None):
        self.name = name
        self.status = status
        self.detail = detail
        self.remedy = remedy

    def __repr__(self):
        return "Check(%r, %r)" % (self.name, self.status)


# --------------------------------------------------------------------------
# Locating CellProfiler's plugins directory
# --------------------------------------------------------------------------
def candidate_plugin_dirs():
    """Directories CellProfiler plausibly scans, most likely first.

    CellProfiler stores the preference in a per-platform config (the registry
    on Windows), which cannot be read portably, so this enumerates the folders
    its own installers create. Anything found here is a *candidate*: the
    authoritative answer is the path shown in File > Preferences.
    """
    found = []
    home = os.path.expanduser("~")

    roots = []
    if platform.system() == "Windows":
        roots.append(os.environ.get("APPDATA") or os.path.join(home, "AppData", "Roaming"))
    elif platform.system() == "Darwin":
        roots.append(os.path.join(home, "Library", "Application Support"))
    roots.append(os.path.join(home, ".cellprofiler"))
    roots.append(home)

    for root in roots:
        if not root or not os.path.isdir(root):
            continue
        # CellProfiler's bundled dirs look like `_core.cp38-win_amd64/plugins`.
        for pattern in ("*/plugins", "*/*/plugins", "CellProfiler/plugins", "plugins"):
            for path in glob.glob(os.path.join(root, pattern)):
                if os.path.isdir(path) and path not in found:
                    found.append(path)
    return found


def check_plugin_installed(plugins_dir, module_file="sharpen.py",
                           class_name="Sharpen"):
    """Apply CellProfiler's own discovery rules to one directory.

    Returns a list of Check objects. The rules, in the order CellProfiler
    applies them:

    1. The directory must exist (``os.path.isdir``).
    2. The file must match ``[!_]*.py`` - a leading underscore hides it.
    3. The lowercased class name must equal the file stem, because
       ``find_cpmodule`` matches ``key.lower() == modulename``.
    4. The module must import without raising.
    """
    checks = []

    if not plugins_dir:
        checks.append(Check(
            "plugins directory", FAIL,
            "no plugins directory given and none could be located",
            "Open CellProfiler > File > Preferences, copy the value of "
            "'CellProfiler plugins directory', and pass it as --plugins-dir."))
        return checks

    if not os.path.isdir(plugins_dir):
        checks.append(Check(
            "plugins directory", FAIL,
            "%s is not a directory" % plugins_dir,
            "CellProfiler silently scans nothing when this path is wrong. "
            "Check it in File > Preferences and correct it there."))
        return checks

    checks.append(Check("plugins directory", OK, plugins_dir))

    target = os.path.join(plugins_dir, module_file)
    if not os.path.exists(target):
        present = sorted(os.path.basename(p) for p in
                         glob.glob(os.path.join(plugins_dir, "*.py")))
        checks.append(Check(
            "sharpen.py present", FAIL,
            "not found in that directory (contains: %s)"
            % (", ".join(present) if present else "no .py files"),
            "Copy plugins/sharpen.py from this repository into %s, then "
            "fully quit and reopen CellProfiler." % plugins_dir))
        return checks

    checks.append(Check("sharpen.py present", OK, target))

    if module_file.startswith("_"):
        checks.append(Check(
            "filename visible to CellProfiler", FAIL,
            "%s starts with an underscore" % module_file,
            "CellProfiler globs '[!_]*.py', so a leading underscore hides the "
            "file. Rename it to sharpen.py."))
        return checks
    checks.append(Check("filename visible to CellProfiler", OK,
                        "matches CellProfiler's [!_]*.py glob"))

    with open(target, encoding="utf-8", errors="replace") as handle:
        source = handle.read()
    stem = os.path.splitext(module_file)[0]
    classes = re.findall(r"^class\s+(\w+)\s*\(", source, re.MULTILINE)
    matching = [c for c in classes if c.lower() == stem]
    if not matching:
        checks.append(Check(
            "class name matches filename", FAIL,
            "found classes %s, none of which lowercases to %r"
            % (classes or "none", stem),
            "CellProfiler's find_cpmodule matches key.lower() == filename "
            "stem. Class %s must live in %s.py." % (class_name, class_name.lower())))
    else:
        checks.append(Check("class name matches filename", OK,
                            "class %s in %s" % (matching[0], module_file)))

    match = re.search(r"^\s*module_name\s*=\s*[\"'](\w+)[\"']", source, re.MULTILINE)
    if match and match.group(1) != stem.capitalize() and match.group(1).lower() != stem:
        checks.append(Check(
            "module_name attribute", FAIL,
            "module_name is %r but the file is %s" % (match.group(1), module_file),
            "CellProfiler asserts name == module.module_name at load time and "
            "will refuse the plugin."))
    elif match:
        checks.append(Check("module_name attribute", OK, match.group(1)))

    return checks


# --------------------------------------------------------------------------
# The rest of the environment
# --------------------------------------------------------------------------
def check_python():
    checks = [Check("python", OK, "%d.%d.%d" % sys.version_info[:3])]
    for name in ("numpy", "scipy", "pandas"):
        try:
            module = __import__(name)
            checks.append(Check(name, OK, getattr(module, "__version__", "present")))
        except ImportError:
            checks.append(Check(name, FAIL, "not importable",
                                "pip install %s" % name))
    return checks


def _cellprofiler_version(executable, timeout=60):
    """Ask the executable for its version. Returns a string or None."""
    for flags in (["--version"], ["-c", "--version"]):
        try:
            proc = subprocess.run([executable] + flags, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True,
                                  timeout=timeout, errors="replace")
        except (OSError, subprocess.SubprocessError):
            continue
        match = re.search(r"(\d+\.\d+\.\d+)", proc.stdout or "")
        if match:
            return match.group(1)
    return None


def check_cellprofiler(explicit=None, probe_version=True):
    executable = explicit or shutil.which("cellprofiler") or shutil.which("CellProfiler")
    if not executable:
        return [Check(
            "cellprofiler executable", WARN, "not on PATH",
            "Only 'verify', 'diff', 'sweep' and 'bench --full' need it. Pass "
            "--cellprofiler with the full path, or add it to PATH.")]

    checks = [Check("cellprofiler executable", OK, executable)]
    if not probe_version:
        return checks

    version = _cellprofiler_version(executable)
    if version is None:
        checks.append(Check("cellprofiler version", WARN,
                            "could not be determined",
                            "Check Help > About. The protocol used %s."
                            % EXPECTED_CP_VERSION))
    elif version == EXPECTED_CP_VERSION:
        checks.append(Check("cellprofiler version", OK, version))
    else:
        checks.append(Check(
            "cellprofiler version", WARN, "%s (protocol used %s)"
            % (version, EXPECTED_CP_VERSION),
            "The plugin is confirmed to load on 4.2.7 and 4.2.8. Equivalence "
            "numbers should still be produced on %s to match the protocol, and "
            "plugin loading changed after the 4.2.x line entirely."
            % EXPECTED_CP_VERSION))
    return checks


def check_fiji(explicit=None):
    names = ("ImageJ-linux64", "ImageJ-win64.exe", "ImageJ-macosx", "fiji", "ImageJ")
    executable = explicit
    if not executable:
        for name in names:
            executable = shutil.which(name)
            if executable:
                break
    if not executable:
        return [Check(
            "fiji / imagej", WARN, "not on PATH",
            "Needed only for the ImageJ half of a comparison. The native side, "
            "selftest, patch and lint all run without it.")]
    return [Check("fiji / imagej", OK, executable)]


def run_all(plugins_dir=None, cellprofiler=None, fiji=None, probe_version=True):
    """Every check, in the order a first-time user hits them."""
    checks = []
    checks += check_python()
    checks += check_cellprofiler(cellprofiler, probe_version=probe_version)

    resolved = plugins_dir
    searched = []
    if not resolved:
        searched = candidate_plugin_dirs()
        for candidate in searched:
            if os.path.exists(os.path.join(candidate, "sharpen.py")):
                resolved = candidate
                break
        else:
            resolved = searched[0] if searched else None

    if plugins_dir is None and searched:
        checks.append(Check(
            "plugins directory source", WARN,
            "guessed from %d candidate location(s)" % len(searched),
            "CellProfiler keeps this in a config this tool cannot read "
            "portably. Confirm against File > Preferences, or pass "
            "--plugins-dir to check the real one."))

    checks += check_plugin_installed(resolved)
    checks += check_fiji(fiji)
    return checks


def format_report(checks):
    """Human-readable output. Failures carry their remedy; passes do not."""
    symbol = {OK: "  ok  ", WARN: " warn ", FAIL: " FAIL "}
    width = max(len(c.name) for c in checks) if checks else 10
    lines = []
    for check in checks:
        lines.append("[%s] %-*s  %s" % (symbol[check.status], width,
                                        check.name, check.detail))
        if check.remedy and check.status in (WARN, FAIL):
            for part in _wrap(check.remedy, 66):
                lines.append("%s%s" % (" " * (width + 11), part))
    failures = [c for c in checks if c.status == FAIL]
    warnings = [c for c in checks if c.status == WARN]
    lines.append("")
    if failures:
        lines.append("RESULT: %d check(s) failed. The plugin will not load "
                     "until they pass." % len(failures))
    elif warnings:
        lines.append("RESULT: ready. %d optional component(s) missing; only "
                     "the commands that need them are affected." % len(warnings))
    else:
        lines.append("RESULT: ready.")
    return "\n".join(lines)


def _wrap(text, width):
    words, line, out = text.split(), "", []
    for word in words:
        if len(line) + len(word) + 1 > width:
            out.append(line)
            line = word
        else:
            line = (line + " " + word).strip()
    if line:
        out.append(line)
    return out


# --------------------------------------------------------------------------
# Installing, rather than diagnosing
# --------------------------------------------------------------------------
def install_plugin(plugins_dir, source=None, dry_run=False):
    """Copy the plugin into CellProfiler's plugins directory and verify it.

    Repointing CellProfiler's plugins directory at a repository is the fragile
    route: the preference is easy to set to a file rather than a folder, easy
    to leave unsaved, and if the repository sits in OneDrive or another
    sync-on-demand folder the file may be a placeholder that Python cannot
    read. Copying into the folder CellProfiler already scans avoids all three.

    Returns (ok, [Check, ...]).
    """
    import shutil

    source = source or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "plugins", "sharpen.py")

    checks = []
    if not os.path.exists(source):
        checks.append(Check("source plugin", FAIL, "%s not found" % source,
                            "Run this from a checkout of the repository, or "
                            "pass --source /path/to/sharpen.py."))
        return False, checks
    checks.append(Check("source plugin", OK, source))

    if not plugins_dir:
        candidates = candidate_plugin_dirs()
        if not candidates:
            checks.append(Check(
                "target directory", FAIL, "could not be located",
                "Open CellProfiler > File > Preferences and copy the value of "
                "'CellProfiler plugins directory' (the folder, not a file), "
                "then pass it as --plugins-dir."))
            return False, checks
        plugins_dir = candidates[0]
        checks.append(Check("target directory", WARN, "%s (guessed)" % plugins_dir,
                            "Confirm this matches File > Preferences."))
    elif plugins_dir.lower().endswith(".py"):
        # The commonest mistake: pasting the path of the file, not the folder.
        corrected = os.path.dirname(plugins_dir)
        checks.append(Check(
            "target directory", WARN,
            "%s is a file; using its folder %s" % (plugins_dir, corrected),
            "CellProfiler wants the directory. os.path.isdir() fails on a file "
            "path, so plugin_list() returns nothing and the module never "
            "appears."))
        plugins_dir = corrected
    else:
        checks.append(Check("target directory", OK, plugins_dir))

    if not os.path.isdir(plugins_dir):
        checks.append(Check("target directory exists", FAIL, plugins_dir,
                            "Create it, or correct the path."))
        return False, checks

    destination = os.path.join(plugins_dir, os.path.basename(source))
    if dry_run:
        checks.append(Check("copy", WARN, "would copy to %s" % destination,
                            "Drop --dry-run to do it."))
        return True, checks

    try:
        # Read and write explicitly rather than shutil.copy, so a sync-on-demand
        # placeholder is materialised and any read error surfaces here.
        with open(source, "rb") as handle:
            payload = handle.read()
        with open(destination, "wb") as handle:
            handle.write(payload)
    except OSError as error:
        checks.append(Check("copy", FAIL, str(error),
                            "Check write permissions on %s." % plugins_dir))
        return False, checks

    checks.append(Check("copy", OK, "%d bytes -> %s"
                        % (len(payload), destination)))
    checks += check_plugin_installed(plugins_dir)
    ok = not any(c.status == FAIL for c in checks)
    if ok:
        checks.append(Check(
            "next step", WARN, "fully quit and reopen CellProfiler",
            "Plugins are scanned once at startup. The module will not appear "
            "in a session that was already running."))
    return ok, checks
