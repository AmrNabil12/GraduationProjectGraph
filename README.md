# Project graph viewer

Run `Start Graph.cmd` to open `index.html` with live updates from the codebase-memory watcher for `D:/GraduationProject`. Keep the watcher running. The page refreshes its graph after a completed index update, without rebuilding the viewer.

## Automatic groups

The sidebar is derived from the current graph rather than a fixed list of project components:

- Root files and shallow application modules have separate groups, such as `generate`, `pipeline / image_prep` and `pipeline / unity`.
- Nested application code groups by its package/subfolder. Test files group by their test folder and are disabled initially.
- Vendor folders (`third_party`, `vendor`, etc.) identify dependencies automatically. Existing directory declarations at the start of bullet points in `THIRD_PARTY_NOTICES.md`, `NOTICE.md` or `NOTICE` identify other checked-in dependency roots.
- Only populated groups are emitted. Deleted source files, their relationships and orphan package/HTTP placeholders are removed during export, including when an older index still mentions them.

On every live update, the page rebuilds the sidebar and scope options, preserves checkbox choices for groups that still exist, enables new groups according to their defaults, and clears scopes that were deleted. Diagram lanes follow parent folders so finer sidebar filters do not make the layout excessively wide.

## Publish the saved page

Run `Push Graph.cmd`. It reads a consistent completed watcher snapshot, saves that data inside the existing `index.html`, commits changes and pushes to the `project-graph` branch of `AmrNabil12/GraduationProjectGraph`. If the data is unchanged, it reports that explicitly and still pushes any pending commits. The page keeps the name `index.html`.

The live local view follows the watcher. The GitHub copy contains the snapshot from the latest push; publishing remains an explicit action.

## Checks

From this folder, using the project Python environment:

```powershell
D:/GraduationProject/venv/Scripts/python.exe -m unittest discover -s tests -q
node tests/test_sidebar.mjs
```

The browser regression requires Node 22+ and Edge or Chrome. Set `CHROME_PATH` if the executable is elsewhere. It uses a separate temporary headless browser profile and checks live additions/removals, dependency sections, filter preservation, scopes and reset behavior.
