# Spatiala codebase explorer

Run `Start Graph.cmd` to open `index.html` with live updates from the codebase-memory watcher for `D:/GraduationProject`. Keep the watcher running. The page refreshes its graph after a completed index update, without rebuilding the viewer.

## Automatic groups

The sidebar is derived from the current graph rather than a fixed list of project components:

`graph_data.py` reads each indexed node's current file path and derives its group and parent lane. There is no list of application module names to maintain. Renaming, moving, adding or deleting files changes the groups in the next completed export; the frontend reconciles those group descriptors on refresh. Regression tests cover moving a module into a previously unknown folder while the old index rows still exist.

- Root files and shallow application modules have separate groups, such as `generate`, `pipeline / image_prep` and `pipeline / unity`.
- Nested application code groups by its package/subfolder. Test files group by their test folder and are disabled initially.
- Vendor folders (`third_party`, `vendor`, etc.) identify dependencies automatically. Existing directory declarations at the start of bullet points in `THIRD_PARTY_NOTICES.md`, `NOTICE.md` or `NOTICE` identify other checked-in dependency roots.
- Only populated groups are emitted. Deleted source files, their relationships and orphan package/HTTP placeholders are removed during export, including when an older index still mentions them.

On every live update, the page rebuilds the sidebar and scope options, preserves checkbox choices for groups that still exist, enables new groups according to their defaults, and clears scopes that were deleted. Diagram lanes follow parent folders so finer sidebar filters do not make the layout excessively wide.

## Publish the saved page

Run `Push Graph.cmd`. It reads a consistent completed watcher snapshot, saves that data inside the existing `index.html`, commits changes and pushes to the `project-graph` branch of `AmrNabil12/GraduationProjectGraph`. If the data is unchanged, it reports that explicitly and still pushes any pending commits. The page keeps the name `index.html`.

## Local and Vercel versions

Both versions share `index.html` as their source, including the Spatiala wordmark, image-to-3D icon, sidebar logic and embedded graph data.

| Version | Behavior |
|---|---|
| Local `index.html` through `Start Graph.cmd` or a local file | Connects to the local watcher; groups update after index changes |
| Vercel's generated `public/index.html` | Published snapshot; no watcher script, API polling or reconnect state |

`vercel.json` runs `npm test && npm run build` and publishes only `public/`. `build_public.mjs` removes the complete local watcher script and fixes the viewer to snapshot mode while preserving the graph data and interactive controls. The shared source also guards watcher startup to local files/loopback hosts, so serving it directly on another host does not start a connection. Vercel's build/output settings follow its [file-based configuration](https://vercel.com/docs/project-configuration/vercel-json).

Run `npm run build` to preview the published version locally. The generated `public/` folder is ignored by Git; Vercel builds it from the latest pushed snapshot. `Push Graph.cmd` remains the publishing command. No second viewer template is maintained.

The flowing wordmark embeds [Allura from Google Fonts](https://github.com/google/fonts/tree/main/ofl/allura), without an external font request. Its SIL Open Font License is included inside the HTML and in `assets/fonts/Allura-OFL.txt`. The SVG mark depicts an image becoming a spatial 3D object.

## Checks

From this folder, using the project Python environment:

```powershell
D:/GraduationProject/venv/Scripts/python.exe -m unittest discover -s tests -q
npm test
npm run build
node tests/test_sidebar.mjs
```

The browser regression requires Node 22+ and Edge or Chrome. Set `CHROME_PATH` if the executable is elsewhere. It uses a separate temporary headless browser profile and checks live additions/removals, dependency sections, filter preservation, scopes and reset behavior. It also opens the published page and checks zero watcher requests, search, font loading, branding and the mobile header.
