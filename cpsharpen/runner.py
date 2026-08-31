"""Invoke CellProfiler 4.2.x headless."""

import os
import shutil
import subprocess


def find_cellprofiler(explicit=None):
    if explicit:
        return explicit
    for name in ("cellprofiler", "CellProfiler"):
        path = shutil.which(name)
        if path:
            return path
    return None


def run_pipeline(cellprofiler, pipeline, input_dir, output_dir,
                 plugins_dir=None, extra_args=(), log_path=None):
    """Run ``cellprofiler -c -r -p PIPE -i IN -o OUT``.

    Flags are those of CellProfiler 4.2.x: ``-c`` run headless, ``-r`` run the
    pipeline immediately, ``-p`` pipeline file, ``-i`` default input directory,
    ``-o`` default output directory, ``--plugins-directory`` plugin folder.
    """
    os.makedirs(output_dir, exist_ok=True)
    cmd = [cellprofiler, "-c", "-r",
           "-p", os.path.abspath(pipeline),
           "-i", os.path.abspath(input_dir),
           "-o", os.path.abspath(output_dir)]
    if plugins_dir:
        cmd += ["--plugins-directory", os.path.abspath(plugins_dir)]
    cmd += list(extra_args)

    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, errors="backslashreplace")
    if log_path:
        with open(log_path, "w") as handle:
            handle.write(" ".join(cmd) + "\n\n" + (proc.stdout or ""))
    return proc.returncode, (proc.stdout or ""), cmd
