#!/usr/bin/env python3
"""
WALKER (06.12.2026): trial 3-way merge of Walker's code changes onto ioquake3.

For every file under code/ that Walker changed since the tag q3-original:
  base   = the file at q3-original (id Software 1.32 source),
  theirs = the file at the given Walker revision,
  ours   = the same file in an ioquake3 checkout (path mapped to ioquake3's layout).
git merge-file merges them; files added by Walker are copied as they are.

Usage:
  ioq3_merge.py <walker repo> <ioquake3 checkout> [<walker revision>] [--write <output dir>]

Without --write it only prints per-directory statistics and the list of conflicts.
With --write the merged files (with conflict markers where needed) are written into
<output dir> using ioquake3 paths, ready to be copied over an ioquake3 checkout.
Plan: walker/docs/ioq3_port_plan.md.
"""
import collections
import os
import subprocess
import sys
import tempfile

# Files that ioquake3 keeps in another directory than id's source
MOVED_FILES = {
    "code/game/q_shared.h": "code/qcommon/q_shared.h",
    "code/game/q_shared.c": "code/qcommon/q_shared.c",
    "code/game/q_math.c": "code/qcommon/q_math.c",
    "code/game/surfaceflags.h": "code/qcommon/surfaceflags.h",
    "code/cgame/tr_types.h": "code/renderercommon/tr_types.h",
}


def map_path(ioq3_root, path):
    if path in MOVED_FILES:
        return MOVED_FILES[path]
    parts = path.split("/")
    if len(parts) > 2 and parts[1] == "renderer":
        name = parts[-1]
        if os.path.exists(os.path.join(ioq3_root, "code", "renderercommon", name)):
            return "code/renderercommon/" + name
        return "code/renderergl1/" + name
    return path


def git_show(repo, revision, path):
    result = subprocess.run(["git", "-C", repo, "show", f"{revision}:{path}"], capture_output=True)
    return result.stdout if result.returncode == 0 else None


def main():
    args = [arg for arg in sys.argv[1:]]
    output_dir = None
    if "--write" in args:
        index = args.index("--write")
        output_dir = args[index + 1]
        del args[index:index + 2]
    if len(args) < 2:
        print(__doc__)
        return 1
    walker_repo, ioq3_root = args[0], args[1]
    revision = args[2] if len(args) > 2 else "HEAD"

    listing = subprocess.run(["git", "-C", walker_repo, "diff", "--name-status", "q3-original", revision, "--", "code"],
                             capture_output=True, text=True, check=True).stdout.split("\n")
    stats = collections.defaultdict(lambda: {"clean": 0, "conflicted": 0, "hunks": 0, "added": 0, "no_target": 0})
    report = []
    with tempfile.TemporaryDirectory() as work:
        for line in listing:
            if not line.strip():
                continue
            status, path = line.split("\t", 1)
            folder = path.split("/")[1] if path.count("/") > 1 else "(root)"
            target = map_path(ioq3_root, path)
            theirs = git_show(walker_repo, revision, path)
            if status.startswith("A"):
                stats[folder]["added"] += 1
                if output_dir and theirs is not None:
                    destination = os.path.join(output_dir, target)
                    os.makedirs(os.path.dirname(destination), exist_ok=True)
                    open(destination, "wb").write(theirs)
                continue
            if status.startswith("D"):
                report.append(f"DELETED IN WALKER {path}")
                continue
            target_full = os.path.join(ioq3_root, target)
            if not os.path.exists(target_full):
                stats[folder]["no_target"] += 1
                report.append(f"NO TARGET  {path}")
                continue
            base = git_show(walker_repo, "q3-original", path)
            files = {"ours": open(target_full, "rb").read(), "base": base, "theirs": theirs}
            for name, data in files.items():
                open(os.path.join(work, name), "wb").write(data)
            result = subprocess.run(["git", "merge-file", "-q", "-L", "ioquake3", "-L", "q3-original", "-L", "walker",
                                     os.path.join(work, "ours"), os.path.join(work, "base"), os.path.join(work, "theirs")])
            if result.returncode == 0:
                stats[folder]["clean"] += 1
            else:
                stats[folder]["conflicted"] += 1
                stats[folder]["hunks"] += result.returncode
                report.append(f"CONFLICT {result.returncode:3d} {path} -> {target}")
            if output_dir:
                destination = os.path.join(output_dir, target)
                os.makedirs(os.path.dirname(destination), exist_ok=True)
                open(destination, "wb").write(open(os.path.join(work, "ours"), "rb").read())

    totals = collections.Counter()
    print(f"{'folder':10s} {'clean':>6s} {'confl.':>6s} {'hunks':>6s} {'added':>6s} {'no tgt':>6s}")
    for folder, values in sorted(stats.items()):
        print(f"{folder:10s} {values['clean']:6d} {values['conflicted']:6d} {values['hunks']:6d} "
              f"{values['added']:6d} {values['no_target']:6d}")
        totals.update(values)
    print(f"{'total':10s} {totals['clean']:6d} {totals['conflicted']:6d} {totals['hunks']:6d} "
          f"{totals['added']:6d} {totals['no_target']:6d}")
    print("\n".join(sorted(report)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
