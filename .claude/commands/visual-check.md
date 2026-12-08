---
description: "Render the Godot client and look at the result: verify a front-end change visually instead of trusting the diff"
allowed-tools: ["Read", "Glob", "Grep", "Bash"]
---

# Visual check

GUT asserts node state, not pixels: clipped text, overflowing panels, a value rendered as `0.0`, or an element hidden behind another all pass it. Render the client and look. `$ARGUMENTS` may name a branch or a capture scene. Environment facts (port 8000, `override.cfg`) are in `.claude/dev-loop.md`.

1. **Backend first,** serving the code under test. Check what holds port 8000 and from which worktree. Otherwise start yours from the worktree root with `$PY -m uvicorn agrogame.api.app:create_app --factory --port <port>`, plus an uncommitted `BASE_URL` patch if not 8000. Without a backend the frame shows `Creating game...` and is worthless.
2. **Render frames:**
   ```bash
   OUT=<scratch>/visual-$(date +%s); mkdir -p $OUT
   godot --path game --write-movie $OUT/shot.png --fixed-fps 20 --quit-after 100 > $OUT/godot.log 2>&1
   ```
   With the default debug flags, 100 frames reach day 21 with the Soil Analysis panel open. Raise `--quit-after` for later states. `--resolution` is ignored by the movie writer; for a detailed frame set a 3840×2160 viewport in `game/override.cfg` (never commit it).
3. **Look at the last frame** with the Read tool. Check that the changed element appears, shows plausible values, is not clipped or overlapping, and that nothing else moved.
4. **Read the log** for new runtime errors (`grep -iE "error|warning" $OUT/godot.log`). They never fail CI.
5. **Interactions** (popups, previews, hover, post-click states) never render headless. Use a capture scene (pattern: `game/scenes/crop_grid_capture.tscn`), or a scene with a stubbed API, or verify the strings at the layer below. Say which you did.

Report the frame you looked at and what it showed. Never describe what you did not see. Whether it looks good is a taste question for Edwin; that it renders, fits and shows the right value is yours to verify.
