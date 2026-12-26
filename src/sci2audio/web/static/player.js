// The read-along player (#78, OU-02; D-294 to D-303) and the Listen page around it: the
// highlight, the dock and the context panel (#392, #393), Focus listening and the keys
// (#394).
// Loaded only by the listen page, after app.js, whose `tr`, `say` and `typing` it uses
// (D-302).
//
// The page holds the text; every sentence the voice reads is an element `.s` with the
// number of its first chunk. The data block holds, per chunk, [start, end, chapter,
// element id] on the book's timeline, and per chapter its audio file and where the
// book's time 0 lies in that file's timeline (`offset`), so the time in the file is
// `book time - offset` (docs/readalong-format.md).
"use strict";

const SCROLL_KEYS = new Set(["PageUp", "PageDown", "Home", "End", "ArrowUp", "ArrowDown", " "]);
const RESTART_AFTER = 1.5; // seconds into a sentence after which "previous" restarts it

function readAlong() {
  const block = document.getElementById("player-data");
  const audio = document.getElementById("audio");
  if (!block || !audio) return;
  const data = JSON.parse(block.textContent);
  const chunks = data.chunks; // [start, end, chapter, element id]
  // each chunk's sentence, by its first chunk: the pieces of a sentence cut for the voice
  // are one sentence (#480); every other chunk is its own
  const firstOf = chunks.map((_, n) => data.sentences?.[n] ?? n);
  const chapters = data.chapters; // {title, file, offset, start, first}
  // each file's address is made here from the document id and the file's bare name
  const base = `/api/v1/documents/${encodeURIComponent(data.document)}/audiobook/`;
  const source = (c) => base + encodeURIComponent(chapters[c].file);
  const text = document.getElementById("text");
  const play = document.getElementById("play");
  const now = document.getElementById("now");
  // Settings' "Keep the sentence being read in the middle" (#2624): off, the page moves only
  // for a jump the listener makes
  const scrolls = document.getElementById("listen").dataset.scroll !== "off";
  const back = document.getElementById("back-to-reading");
  const speed = document.getElementById("speed");
  const bar = document.getElementById("dock");
  const timeline = document.getElementById("timeline");
  const clock = document.getElementById("clock");
  const reading = document.getElementById("reading"); // only when announcing is on (#388)
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
  let total = clockOf(Number(timeline.max) || 0); // grows with a book still being made (#724)

  let loaded = -1; // the chapter whose file the audio element holds
  let current = -1; // the chunk highlighted
  let marked = null; // its element
  let markTold = false; // its words were told to screen readers (#2462)
  let following = true; // false after the person scrolled away by hand (D-301)
  let selecting = false; // the pointer is held down on the text (#2624)
  // set before the layout can first change (#2457): the sentence reveal() brings into view,
  // the frame that watches its scroll end, the frame keepInView() waits for
  let aim = null;
  let settling = 0;
  let keeping = 0;
  let frame = 0;
  // a jump waiting for its file to load or the seek before it to end: {event, run, time}
  let pending = null;
  // a pause made while a seek runs: Linux WebKit loses it and plays on after `seeked` (#2521)
  let holdPause = false;
  const isPlaying = () => !audio.paused && !holdPause;
  // In WebKit on Linux (GStreamer), a seek close to a chapter file's end can finish
  // (seeked) and then stall or suspend with paused false and currentTime stuck
  // at the seek target even though the file is buffered to its end (#2524). In WebKit
  // on macOS, resuming playback (play or playing) can likewise leave currentTime
  // frozen while paused is false and audio is buffered ahead (#2526). Watch a playing
  // seek or resume until currentTime moves; if it stalls or stays frozen, seek slightly
  // and play again, a bounded number of times. Then look on now and then while the voice
  // plays, since it can also freeze just after it moved, or before its file is buffered.
  const STALL_WAIT = 500; // ms with no movement before nudging
  const STALL_BACK = 0.25; // s stepped back per nudge to clear a stuck frame boundary
  const STALL_MAX = 2; // maximum recovery nudges until the voice has played on by STALL_CLEAR
  const STALL_LOOK = 2000; // ms between two looks at a voice that moved
  const STALL_CLEAR = 1; // s past the frozen place that end its count of nudges
  // { origin, target, attempts, stuck: the last frozen place, timer, seeked, moved }
  let stallWatch = null;

  function clearStallWatch() {
    if (!stallWatch) return;
    clearTimeout(stallWatch.timer);
    stallWatch = null;
  }

  function hasBufferedAhead(at) {
    const dur = audio.duration;
    if (!Number.isFinite(dur) || dur <= 0) return false;
    const need = Math.min(dur - 0.05, at + 0.5);
    const ranges = audio.buffered;
    for (let i = 0; i < ranges.length; i++) {
      if (ranges.start(i) <= at + 0.05 && ranges.end(i) >= need) return true;
    }
    return false;
  }

  function watchSeekStall(at) {
    clearStallWatch();
    stallWatch = {
      origin: at, target: at, attempts: 0, stuck: 0, timer: 0, seeked: false, moved: false,
    };
  }

  // the voice moved, or can't be helped now: look again later
  function lookLater() {
    clearTimeout(stallWatch.timer);
    stallWatch.moved = true;
    stallWatch.seeked = true;
    stallWatch.origin = stallWatch.target = audio.currentTime;
    stallWatch.timer = setTimeout(nudgeStalledSeek, STALL_LOOK);
  }

  function armStallTimer() {
    if (!stallWatch || !isPlaying() || pending || audio.seeking || audio.ended || audio.error) return;
    stallWatch.seeked = true;
    stallWatch.target = audio.currentTime;
    // a seek of the system's media controls: the nudges start from its place
    if (stallWatch.moved) stallWatch.origin = audio.currentTime;
    stallWatch.moved = false;
    clearTimeout(stallWatch.timer);
    stallWatch.timer = setTimeout(nudgeStalledSeek, STALL_WAIT);
  }

  function checkStallProgress() {
    if (!stallWatch || !stallWatch.seeked || stallWatch.moved) return;
    if (Math.abs(audio.currentTime - stallWatch.target) >= 0.01) lookLater();
  }

  function nudgeStalledSeek() {
    if (!stallWatch || !stallWatch.seeked) return;
    clearTimeout(stallWatch.timer);
    stallWatch.timer = 0;
    if (!isPlaying() || audio.ended || audio.error) {
      clearStallWatch();
      return;
    }
    const moved = Math.abs(audio.currentTime - stallWatch.target) >= 0.01;
    if (moved && audio.currentTime > stallWatch.stuck + STALL_CLEAR) stallWatch.attempts = 0;
    if (
      moved || pending || audio.seeking || !hasBufferedAhead(audio.currentTime) ||
      stallWatch.attempts >= STALL_MAX
    ) {
      lookLater();
      return;
    }
    stallWatch.attempts += 1;
    stallWatch.stuck = stallWatch.origin;
    stallWatch.seeked = false;
    stallWatch.moved = false;
    let back = Math.max(0, stallWatch.origin - STALL_BACK * stallWatch.attempts);
    const dur = audio.duration;
    if (
      loaded >= 0 &&
      skippedHolding(chunkAt(back + chapters[loaded].offset)) &&
      Number.isFinite(dur) &&
      stallWatch.origin + 0.05 * stallWatch.attempts < dur - 0.05
    ) {
      back = stallWatch.origin + 0.05 * stallWatch.attempts;
    } else if (Math.abs(audio.currentTime - back) < 0.001 && Number.isFinite(dur) && dur > 0.1) {
      back = Math.min(dur - 0.05, 0.05 * stallWatch.attempts);
    }
    stallWatch.target = back;
    if (Math.abs(audio.currentTime - back) >= 0.001) {
      ownSeek = true;
      audio.currentTime = back;
    } else {
      stallWatch.seeked = true;
      stallWatch.timer = setTimeout(nudgeStalledSeek, STALL_WAIT);
    }
    audio.play().catch(() => {});
  }

  function pauseAudio() {
    // WebKit can fire play even after seeked and a successful pause, while it
    // still has only the current frame at the seek target (#2679).
    const settling = audio.readyState === audio.HAVE_CURRENT_DATA && stallWatch?.seeked && !stallWatch.moved;
    if (audio.seeking || settling) holdPause = true;
    clearStallWatch();
    audio.pause();
    showPlaying(false);
  }
  let touched = false; // the person played or moved: from then on the position is kept
  let savedAt = 0; // when the position was last sent (performance.now())
  let lastSent = ""; // the body of the last save, until it failed: the same place is sent once (#763)
  let focusing = false; // Focus listening is shown (#394)
  let panelByKey = null; // P: shows or hides the panel, leaving the focus where it is (#461)
  let growing = null; // a book still being made (#724), see grow()

  // the footnote strip (#2309) stays at the foot of the text column, above the dock
  const stripArea = document.getElementById("footnotes");

  // the dock is pinned to the window's foot only while it takes at most a quarter of the
  // window, and then nothing focused or scrolled to may hide under it (WCAG 1.4.10, 2.4.11):
  // the page gets room below and scroll padding. The footnote strip stays above it while it
  // keeps within its handle's limits, at most 40% of the window with 200 px left to the
  // text above it (#2312), and adds its height. Pinning changes neither height, so the
  // observer below does not loop.
  const TEXT_ROOM = 200; // the least the text keeps above the strip (#2312)
  const docked = () => (bar.offsetHeight <= window.innerHeight / 4 ? bar.offsetHeight : 0);
  let stripSize = null; // the strip's handle, below
  function pad() {
    stripSize?.update(); // the window, or the dock's room, may hold the strip to other limits
    const root = document.documentElement;
    const height = bar.offsetHeight;
    const dock = docked();
    const fits = dock > 0;
    const strip = stripArea ? stripArea.offsetHeight : 0; // 0 while hidden (Focus listening)
    // a pixel's grace: the strip's height is drawn in fractions of one
    const stripFits =
      strip > 0 && strip <= 0.4 * window.innerHeight + 1 && window.innerHeight - dock - strip >= TEXT_ROOM - 1;
    const below = dock + (stripFits ? strip : 0);
    stripArea?.classList.toggle("pinned", stripFits);
    bar.classList.toggle("pinned", fits);
    root.classList.toggle("dock-pinned", fits);
    root.style.setProperty("--dock-h", fits ? `${height}px` : "0px");
    root.style.scrollPaddingBottom = below ? `${below + 8}px` : "";
  }
  pad();
  const layout = layoutStore(); // how the listener left the pane and the strip (#2317, #2318)
  // the strip folds to a bar and back (#2310, spec #2294 decision 19), and the page pins it
  // again. Every change the listener makes, by its buttons or its handle, is kept for every
  // document (#2318); a start state, a document with no note, is none. Its notes leave the
  // text or come back (#2311), so the bar and the flags beside the text move.
  const stripFold = foldable(stripArea, (minimised, chosen) => {
    pad();
    placeBars();
    if (chosen) keepStrip(true);
    keepInView(); // its notes leave the text or come back, and its room changes (#2457)
    noteInView();
  });

  // its handle sizes it (#2312, spec decision 19): at least its head and two lines of note
  // text, at most 40% of the window, and never so tall that the text above it keeps less
  // than 200 px beside the pinned dock, unless the minimum leaves it less; a fifth of the
  // window by default. While it is hidden (Focus listening) it has no limits, and its height
  // waits. The height is kept for every document with its state (#2318).
  function stripLimits() {
    const head = stripArea.querySelector(".area-head");
    if (!head || !stripArea.getClientRects().length) return null;
    // two lines of a note as the list draws them, its own padding with them; measured in
    // the head, which the bar keeps, so the minimised strip knows them too
    const probe = document.createElement("ol");
    probe.className = "strip-list";
    probe.setAttribute("aria-hidden", "true");
    probe.style.cssText = "position: absolute; left: 0; right: 0; visibility: hidden";
    const item = document.createElement("li");
    item.className = "strip-item";
    item.append("0", document.createElement("br"), "0");
    probe.append(item);
    head.append(probe);
    const lines = probe.getBoundingClientRect().height;
    probe.remove();
    // the head's own line: the bar adds padding below it, the shown strip none
    const style = getComputedStyle(head);
    const line = head.getBoundingClientRect().height - parseFloat(style.paddingBottom);
    const border = parseFloat(getComputedStyle(stripArea).borderTopWidth);
    const whole = document.documentElement.clientHeight;
    return {
      min: Math.ceil(border + line + lines),
      max: Math.min(0.4 * whole, whole - docked() - TEXT_ROOM),
      initial: STRIP_INITIAL * whole, // app.js, which Settings shares
    };
  }
  const keepStrip = layout.keeper("footnotes", 40, stripFold, () => stripSize);
  stripSize = resizable(document.getElementById("footnotes-handle"), stripFold, {
    limits: stripLimits,
    draw: (px) => stripArea.style.setProperty("--strip-size", `${px}px`),
    share: Number(stripArea?.dataset.stripSize) || null, // the height the page was drawn at
    chosen: keepStrip,
  });
  pad();
  const padded = () => {
    pad();
    keepInView(); // less room or more above the dock (#2457)
  };
  if (window.ResizeObserver) {
    const observer = new ResizeObserver(padded);
    observer.observe(bar);
    if (stripArea) observer.observe(stripArea);
  }
  window.addEventListener("resize", padded);

  if (data.mode === "m4b" && !audio.canPlayType('audio/mp4; codecs="mp4a.40.2"')) {
    say(tr("player.cannot_play"), true);
  }

  // ---- time --------------------------------------------------------------------------

  function chapterAt(time) {
    let found = 0;
    for (let c = 0; c < chapters.length; c++) if (chapters[c].start <= time) found = c;
    return found;
  }

  function bookTime() {
    return audio.currentTime + (loaded < 0 ? 0 : chapters[loaded].offset);
  }

  // the last chunk that started at or before `time` (-1 before the first)
  function chunkAt(time) {
    let low = 0;
    let high = chunks.length - 1;
    let found = -1;
    while (low <= high) {
      const middle = (low + high) >> 1;
      if (chunks[middle][0] <= time + 0.0005) {
        found = middle;
        low = middle + 1;
      } else high = middle - 1;
    }
    return found;
  }

  // ---- the figures pane (#2297, spec #2294 decisions 5 and 9) ---------------------------
  // The page draws every item hidden, and the show events say from when each one shows:
  // [at, chunk, block, reason], sorted by time, ties in reading order. An item reached shows
  // once, at the place of its latest event at or before the time: the newest first and
  // large, earlier ones smaller below. Items placed at one moment (formulas skipped silently
  // side by side) are one group in reading order, so a derivation reads from top to bottom,
  // and the newest group is large as a whole (#2463); an item the text refers to again
  // ("referenced", #2472) stands on its own, so of several named at once the last is on
  // top. A rewind or a jump takes away what lies after it, and moving past brings it back.
  // A reference minds the listener: it waits while they have scrolled the list, and it
  // leaves an item they brought up with "Shown beside" on top.
  const paneList = document.getElementById("figures-list");
  // before the first item one quiet line says where it will appear (#2299, spec decision 8)
  const paneFirst = document.getElementById("figures-first");
  const shows = data.shows || [];
  const paneItems = new Map(
    paneList ? [...paneList.children].map((item) => [Number(item.dataset.block), item]) : [],
  );
  let showsBefore = 0; // how many events the pane shows: those at or before its time
  let fronted = null; // the item "Shown beside" put on top, until a placed event or a move

  // how many show events lie at or before `time`, with chunkAt's tolerance
  function showsAt(time) {
    let low = 0;
    let high = shows.length;
    while (low < high) {
      const middle = (low + high) >> 1;
      if (shows[middle][0] <= time + 0.0005) low = middle + 1;
      else high = middle;
    }
    return low;
  }

  // the items shown after the first `count` events, as groups of one moment each, newest
  // first: each item once, where its latest event puts it
  function groupsAfter(count) {
    const seen = new Set();
    const groups = [];
    for (let end = count; end > 0; ) {
      let start = end - 1;
      const together = (n) => shows[n][3] === "placed" && shows[n][0] === shows[end - 1][0];
      if (together(start)) while (start > 0 && together(start - 1)) start--;
      const group = [];
      for (let n = end - 1; n >= start; n--) {
        const block = shows[n][2];
        if (seen.has(block)) continue;
        seen.add(block);
        const item = paneItems.get(block);
        if (item) group.unshift(item);
      }
      if (group.length) groups.push(group);
      end = start;
    }
    return groups;
  }

  // the first item in view that stays, and where it stands: the listener scrolled down to
  // it, so what comes on top must leave it there. At the top, the newest comes into view.
  function paneAnchor(staying) {
    if (paneList.scrollTop <= 0) return null;
    const top = paneList.getBoundingClientRect().top;
    for (const item of paneList.children) {
      if (item.hidden || !staying.has(item)) continue;
      const box = item.getBoundingClientRect();
      if (box.bottom > top) return { item, at: box.top - top };
    }
    return null;
  }

  // true if the events from `from` up to `count` are all references: the voice went on
  // over them, and no item was placed
  function onlyReferenced(from, count) {
    if (from < 0 || from >= count) return false;
    for (let n = from; n < count; n++) if (shows[n][3] === "placed") return false;
    return true;
  }

  function showItems(time) {
    if (!paneList) return;
    const count = showsAt(time);
    if (count === showsBefore) return;
    const referenced = onlyReferenced(showsBefore, count);
    // the listener scrolled the list to look at something: references wait until they are
    // back at its top, an item is placed or they move (#2472, decision 18)
    if (referenced && paneList.scrollTop > 0) return;
    showsBefore = count;
    if (!referenced) fronted = null;
    const groups = groupsAfter(count);
    let wanted = groups.flat();
    let newest = new Set(groups[0] || []);
    if (fronted) {
      // the listener's choice stays on top over references, the others sorted below it
      wanted = [fronted, ...wanted.filter((item) => item !== fronted)];
      newest = new Set([fronted]);
    }
    const staying = new Set(wanted);
    const anchor = paneAnchor(staying);
    const focused = paneList.contains(document.activeElement) ? document.activeElement : null;
    // only an item whose place changed is moved, so the focus inside one mostly stays
    wanted.forEach((item, n) => {
      if (paneList.children[n] !== item) paneList.insertBefore(item, paneList.children[n] || null);
      item.hidden = false;
      item.classList.toggle("newest", newest.has(item));
    });
    for (const item of paneItems.values()) {
      if (staying.has(item)) continue;
      item.hidden = true;
      item.classList.remove("newest");
    }
    if (paneFirst) paneFirst.hidden = wanted.length > 0;
    const kept = focused && !focused.closest("[hidden]");
    if (kept && document.activeElement !== focused) focused.focus({ preventScroll: true });
    if (anchor) {
      const top = paneList.getBoundingClientRect().top;
      paneList.scrollTop += anchor.item.getBoundingClientRect().top - top - anchor.at;
    }
    keepItemMenu(); // an item's open menu (#2470)
  }

  // A notice box's "Shown beside" button brings its item to the top of the pane, large,
  // also one the voice has not reached yet; nothing plays and the audio stays (#2300, spec
  // #2294 decision 7). It stays there until the next placed event, or a jump, sorts the list
  // again: a reference leaves it on top (#2472), else it would take the listener's choice
  // away within seconds.
  function front(block) {
    const item = paneItems.get(block);
    if (!item) return;
    for (const other of paneItems.values()) other.classList.remove("newest");
    paneList.prepend(item);
    item.hidden = false;
    item.classList.add("newest");
    if (paneFirst) paneFirst.hidden = true;
    paneList.scrollTop = 0;
    fronted = item;
    keepItemMenu();
  }

  // ---- the cue for an item skipped silently (#2340, spec #2294 decisions 5, 17 and 24) -----
  // The voice says nothing at such an item, so the listener's cue (Settings) is given when
  // the playback reaches its placed event. `passed` is how many events it has reached or a
  // move has landed beyond: it only grows while the voice goes on, over a skipped footnote
  // and into the next chapter's file too, so each event cues once, and every move by the
  // listener sets it to the place it lands on, which cues nothing.
  const silentItems = new Set(data.silent || []);
  const FLASH = 700; // ms; as long as app.css's fade
  let passed = 0;
  let ownSeek = false; // this page just asked for a seek; any other is the system's

  function passItems(time) {
    if (loaded < 0 || pending || audio.seeking) return;
    const count = showsAt(time);
    if (count <= passed) return;
    const reached = shows.slice(passed, count);
    passed = count;
    if (reached.some((event) => silentItems.has(event[2]) && event[3] === "placed")) cue();
  }

  // one tone for the items reached at once, also where no pane shows (#2341). One flash at a
  // time: items close together never flicker. The minimised pane and Focus listening, which
  // shows no pane, give none, also not later.
  function cue() {
    if (listen.dataset.silentCue === "sound") sound("silent");
    if (listen.dataset.silentCue !== "flash" || focusing || figuresFold?.minimised()) return;
    if (figures.classList.contains("cued")) return;
    figures.classList.add("cued");
    setTimeout(() => figures.classList.remove("cued"), FLASH);
  }

  // A chapter added to a growing book brings its items, drawn as the page draws its own, and
  // their show events (#2304). The book grows only at its end, so its events follow the
  // page's by time, ties after them in reading order, and the events the pane shows stay
  // its first ones; a sort, should one ever come earlier, has the pane sorted afresh. Its
  // items wait hidden for their events, and the pane's state stays (spec decision 8).
  function takeItems(html, events, silent, rows) {
    for (const block of silent || []) silentItems.add(block);
    takeItemRows(rows); // and the sentences its items are captured at (#2470)
    if (paneList && html) {
      const holder = document.createElement("template");
      holder.innerHTML = html;
      const added = [...holder.content.children];
      paneList.append(holder.content);
      for (const item of added) {
        paneItems.set(Number(item.dataset.block), item);
        figuresIn(item); // in the page: a picture in the template never loads
        drawTex(item);
        watchMaths(item);
        holdPictures(item);
        // drawn disabled until wired, as the page's own (#350)
        for (const button of item.querySelectorAll(".pane-play")) button.disabled = false;
        if (canEnlarge) {
          for (const button of item.querySelectorAll(".pane-enlarge")) button.disabled = false;
        }
        for (const button of item.querySelectorAll(".pane-capture")) button.disabled = Boolean(capturesOff);
      }
    }
    if (!events?.length) return;
    const last = shows.length ? shows[shows.length - 1][0] : -Infinity;
    shows.push(...events);
    if (events[0][0] < last) {
      shows.sort((a, b) => a[0] - b[0]); // stable: ties stay in reading order
      showsBefore = -1;
    }
  }

  // a jump sorts the pane again, also to a place with the same items reached (the references
  // that waited while the list was scrolled count from now on, #2472), and shows the strip's
  // group of the place instead of the notes the listener looked at (#2311, #2314)
  function jumped() {
    showsBefore = -1;
    stripScrolled = false; // the strip's list follows the voice again (#2457)
    if (browsing) {
      browsing = false;
      placeGroup = undefined;
      notesSeen = null;
    }
  }

  // ---- when the pane asks for its pictures (#2461) ----------------------------------------
  // The page draws them with their address held back (`data-src`): a jump shows every item
  // reached at once, and their pictures, asked for all together from the server the audio
  // comes from, held the voice back for seconds. A picture is asked for once its item is in
  // or near the pane's view, or is one of the next items while the voice plays towards it,
  // and never while the audio waits for its file or a seek; then the waiting ones follow.
  const AHEAD = 6; // s of listening before its event that an item's pictures are asked for
  const NEXT_ITEMS = 2; // the items asked for ahead of their event
  const nearby = new Set(); // pictures in or near the pane's view, not asked for yet
  const near =
    paneList && "IntersectionObserver" in window
      ? new IntersectionObserver(
          (entries) => {
            for (const { target, isIntersecting } of entries) {
              if (isIntersecting) nearby.add(target);
              else nearby.delete(target);
            }
            fetchPictures();
          },
          { root: paneList, rootMargin: "50% 0px" },
        )
      : null;

  function fetchPicture(image) {
    nearby.delete(image);
    near?.unobserve(image);
    if (!image.dataset.src) return;
    image.src = image.dataset.src;
    image.removeAttribute("data-src");
  }

  // the audio waits for its file, a seek or, playing, the data to go on with
  function audioWaits() {
    if (!audio.getAttribute("src") || audio.error) return false;
    if (pending || audio.seeking) return true;
    return audio.readyState < (audio.paused ? audio.HAVE_METADATA : audio.HAVE_FUTURE_DATA);
  }

  // the pictures of the next items whose events the playing voice reaches within AHEAD, as
  // long as the pane is seen (not minimised, not in Focus listening)
  function picturesAhead() {
    if (audio.paused || loaded < 0 || !paneList.getClientRects().length) return [];
    const time = bookTime();
    const until = time + AHEAD * (audio.playbackRate || 1);
    const items = new Set();
    for (let n = showsAt(time); n < shows.length && items.size < NEXT_ITEMS; n++) {
      if (shows[n][0] > until) break;
      items.add(shows[n][2]);
    }
    return [...items].flatMap((block) => [
      ...(paneItems.get(block)?.querySelectorAll("img.figure[data-src]") ?? []),
    ]);
  }

  function fetchPictures() {
    if (!paneList || audioWaits()) return;
    for (const image of [...nearby, ...picturesAhead()]) fetchPicture(image);
  }

  function holdPictures(root) {
    // a crop's own width, its printed one and its shape, for the stylesheet: it has its
    // size from the start, the newest item's up to its own width, so the pane stays still
    // when it arrives (#2463, #2518)
    for (const image of root.querySelectorAll("img.figure[data-pixels]")) {
      const [own, width, height] = ["pixels", "width", "height"].map((name) =>
        Number(image.getAttribute(name === "pixels" ? "data-pixels" : name)),
      );
      if (!(own > 0 && width > 0 && height > 0)) continue;
      image.style.setProperty("--own", `${own}px`);
      image.style.setProperty("--printed", `${width}px`);
      image.style.setProperty("--shape", String(width / height));
    }
    for (const image of root.querySelectorAll("img.figure[data-src]")) {
      if (near) near.observe(image);
      else fetchPicture(image); // no observer: as before, all of them
    }
  }
  if (paneList) holdPictures(paneList);
  for (const type of ["loadedmetadata", "seeked", "canplay", "playing", "pause", "error"]) {
    audio.addEventListener(type, fetchPictures);
  }

  // the pane folds to a bar and back; the text's column changes, so its flags move (#2299).
  // Every change the listener makes, by its buttons or its handle, is kept for every
  // document (#2317); a start state is none.
  const figures = document.getElementById("figures");
  const figuresFold = foldable(figures, (minimised, chosen) => {
    keepItemMenu(); // a minimised pane has no Capture menu (#2470)
    placeBars();
    figuresSize?.update();
    if (chosen) keepPane(true);
    keepInView(); // the text's column changes, and the text reflows (#2457)
  });
  // how the listener left it is kept for every document (#2317): its width at most 60%
  const keepPane = layout.keeper("figures", 60, figuresFold, () => figuresSize);

  // its handle sizes it (#2301, spec #2294 decision 19): at least 240 px, at most 60% of the
  // window, and never so wide that the text's column drops under 40ch, unless the minimum
  // leaves it less; by default `paneInitial()` (app.js), which Settings shares. Where the pane
  // does not stand beside the text it has no limits, and its width waits.
  const desk = document.querySelector(".desk");
  function paneLimits() {
    const sheet = document.querySelector(".sheet");
    if (!figures || !desk || !sheet || getComputedStyle(figures).display === "none") return null;
    const column = figures.getBoundingClientRect().width + parseFloat(getComputedStyle(figures).marginLeft);
    const padding = parseFloat(getComputedStyle(sheet).paddingLeft) + parseFloat(getComputedStyle(sheet).paddingRight);
    // 40 of the text's zeros, as wide as 40ch, rounded up: the column lays out in fractions
    // of a pixel, and the text never ends a fraction short
    const probe = document.createElement("span");
    probe.setAttribute("aria-hidden", "true");
    probe.style.cssText = "position: absolute; visibility: hidden; white-space: pre";
    probe.textContent = "0";
    text.append(probe);
    const measure = Math.ceil(40 * probe.getBoundingClientRect().width);
    probe.remove();
    // the desk and the pane share the room the window leaves them: the sheet takes the
    // desk's width up to its own measure, the text its width less the sheet's padding
    const room = column + desk.getBoundingClientRect().width - padding - measure;
    const max = Math.min(0.6 * document.documentElement.clientWidth, room);
    return { min: 240, max, initial: paneInitial() };
  }
  const listen = document.getElementById("listen");
  const figuresSize = resizable(document.getElementById("figures-handle"), figuresFold, {
    limits: paneLimits,
    draw: (px) => listen.style.setProperty("--pane-size", `${px}px`),
    share: Number(listen.dataset.paneSize) || null, // the width the page was drawn at (#2317)
    chosen: keepPane,
  });

  if (figuresSize && desk) {
    // a window of another size, the side panel shown or hidden, Focus left: the room changes
    let sizing = 0;
    const again = () => {
      if (!sizing) sizing = requestAnimationFrame(() => {
        sizing = 0;
        figuresSize.update();
      });
    };
    if (window.ResizeObserver) new ResizeObserver(again).observe(desk);
    window.addEventListener("resize", again);
    document.fonts?.ready.then(again);
  }

  // ---- the footnote strip (#2309, spec #2294 decisions 10 and 13) -----------------------
  // The page draws every note hidden, and the notes' records say from when each one shows:
  // `show` is [at, chunk, block, reason] at the start of the sentence holding its mark. The
  // strip shows one group, the notes whose event names the latest such sentence at or before
  // the time, in reading order, until the next note's sentence starts; before the first, the
  // quiet line. A note is marked while its hint or its text is read, and its group shows
  // then, also where an older audiobook reads it after a later note's sentence. A note left
  // out on Prepare is in its sentence's group as any other, but no chunk reads it, so it is
  // never marked (#2313).
  const stripList = document.getElementById("footnotes-list");
  const stripFirst = document.getElementById("footnotes-first");
  const stripItems = new Map();
  const notes = []; // the records of the drawn notes, sorted by time
  let notesSeen = null; // [how many notes reached, the chunk] the strip was drawn for
  // a group is named by the chunk its notes' events name, null before the first: that of the
  // voice's place, and that of what the strip shows
  let placeGroup;
  let shownGroup = null;
  // the listener put other notes in the strip, by a number in the text (#2311) or an arrow
  // (#2314), until the voice's place has another group, or a jump
  let browsing = false;
  let readNote = null; // the item marked as being read
  let stripScrolled = false; // the listener scrolled the list since it showed this group
  const stripBack = document.getElementById("footnotes-back");
  const stripForward = document.getElementById("footnotes-forward");

  // the strip's items, from the page or a chapter just added, and their records
  function takeNotes(records) {
    if (!stripList) return;
    for (const item of stripList.children) stripItems.set(Number(item.dataset.block), item);
    for (const button of stripList.querySelectorAll(".strip-play")) button.disabled = false; // (#350)
    for (const note of records || []) if (stripItems.has(note.block)) notes.push(note);
    notesSeen = null;
    if (!browsing) placeGroup = undefined;
  }
  takeNotes(data.notes);

  // how many notes show from a time at or before `time`, with chunkAt's tolerance
  function notesAt(time) {
    let low = 0;
    let high = notes.length;
    while (low < high) {
      const middle = (low + high) >> 1;
      if (notes[middle].show[0] <= time + 0.0005) low = middle + 1;
      else high = middle;
    }
    return low;
  }

  // the note whose hint or text chunk `index` is, if any
  function noteRead(index) {
    if (index < 0) return null;
    return (
      notes.find((note) => {
        const from = note.hint ?? note.first;
        return from !== null && from <= index && index <= (note.last ?? from);
      }) || null
    );
  }

  function showNotes(time, index) {
    if (!stripList) return;
    const count = notesAt(time);
    if (notesSeen && notesSeen[0] === count && notesSeen[1] === index) return;
    notesSeen = [count, index];
    const read = noteRead(index);
    const at = read ? read.show[1] : count ? notes[count - 1].show[1] : null;
    if (at !== placeGroup) {
      placeGroup = at;
      browsing = false;
      showGroup(at);
    }
    const reading = read ? stripItems.get(read.block) : null;
    if (reading === readNote) return;
    readNote?.classList.remove("reading");
    readNote = reading;
    readNote?.classList.add("reading");
    noteInView();
  }

  // The note being read comes into view in the strip's list, also the next one of a group
  // that shares a sentence; one taller than the list shows its start (#2457, spec decision
  // 13). A listener who scrolled the list is left alone until the strip shows another group.
  function noteInView() {
    if (!readNote || readNote.hidden || stripScrolled || stripFold?.minimised()) return;
    const list = stripList.getBoundingClientRect();
    const top = list.top + stripList.clientTop;
    const bottom = top + stripList.clientHeight;
    const box = readNote.getBoundingClientRect();
    // whole pixels, rounded so that none of the note is cut off: WebKit scrolls by whole ones
    if (box.top < top || box.height > bottom - top) stripList.scrollTop += Math.floor(box.top - top);
    else if (box.bottom > bottom) stripList.scrollTop += Math.ceil(box.bottom - bottom);
  }

  // the notes of one group, in reading order
  function showGroup(group) {
    const items = notes.filter((note) => note.show[1] === group);
    showInStrip(items.map((note) => stripItems.get(note.block)), group);
  }

  function showInStrip(items, group) {
    // a note that goes while its button has the focus leaves it to the list (#2315)
    const held = document.activeElement?.closest(".strip-item");
    for (const item of stripItems.values()) item.hidden = !items.includes(item);
    if (held?.hidden) stripList.focus({ preventScroll: true });
    stripFirst.hidden = items.length > 0;
    stripList.scrollTop = 0;
    stripScrolled = false;
    shownGroup = group;
    drawArrows();
  }

  // A footnote's number in the text shows its note in the strip, alone, also one the voice
  // has not reached yet; nothing plays and the audio stays (#2311, spec #2294 decision 15).
  // It stays until the strip would show another group, or a jump.
  function showNote(block) {
    const item = stripItems.get(block);
    if (!item) return;
    browsing = true;
    showInStrip([item], notes.find((note) => note.block === block)?.show[1] ?? placeGroup);
  }

  // ---- the strip's arrows (#2314, spec #2294 decision 13) --------------------------------
  // Back and Forward show the group before or after the one shown, never one past the
  // voice's place, and the audio stays. The strip follows the voice again when the next
  // note's sentence starts, and on a jump.

  // the group an arrow goes to from here, if any; from a note a number showed ahead of the
  // voice, Back goes to the group of the voice's place
  function groupBeside(step) {
    const groups = [...new Set(notes.map((note) => note.show[1]))];
    const place = groups.indexOf(placeGroup);
    const to = Math.min(groups.indexOf(shownGroup), step < 0 ? place + 1 : place) + step;
    return to >= 0 && to <= place ? groups[to] : undefined;
  }

  // at an end an arrow is aria-disabled, not disabled, so it keeps the focus
  function drawArrows() {
    for (const [arrow, step] of [[stripBack, -1], [stripForward, 1]]) {
      arrow?.setAttribute("aria-disabled", String(groupBeside(step) === undefined));
    }
  }

  function stepNotes(step) {
    const group = groupBeside(step);
    if (group === undefined) return;
    browsing = group !== placeGroup;
    showGroup(group);
  }
  stripBack?.addEventListener("click", () => stepNotes(-1));
  stripForward?.addEventListener("click", () => stepNotes(1));
  drawArrows();
  for (const arrow of [stripBack, stripForward]) if (arrow) arrow.disabled = false; // (#350)

  // ---- Skip footnotes (#2307, spec #2294 decisions 11 and 13) ----------------------------
  // With the switch on, the voice says a note's hint ("Footnote 1.") and the player goes on
  // after the note: while the time lies between the hint chunk's end and the end of the
  // note's last text chunk, it moves to that end, so the pause after the note stays. The
  // hint is told from the text by its chunk (#2306's records), never by its words; a chunk
  // that reads the hint and the first sentence together is played. It is checked on every
  // frame and on every `timeupdate`, which a hidden window still fires; a move past a
  // chapter's last chunk plays out its file, and `ended` goes on. The files are never
  // changed: an exported MP3 or M4B reads every note in full.
  const skipSwitch = document.getElementById("skip-notes");
  // as the listener last left it, on any document (#2308): the server draws the switch so,
  // and its drawn state is the one taken, never one the browser restored
  let skippingNotes = skipSwitch?.defaultChecked ?? false;
  if (skipSwitch) skipSwitch.checked = skippingNotes;
  // {hint, from, last, note}: the note's chunks `from` to `last` are skipped, `note` its record
  const skippable = [];
  const readNotes = new Map(); // the record of each note the audiobook reads, by its block
  let chosenNote = null; // the note a jump went into on purpose: it plays in full
  let skippedNote = null; // the note last moved past, until the voice leaves it
  // one note plays and the voice then goes back (#2315): {note, c, time, chosen}, the note's
  // record and the listener's place, its chapter, its time and the note chosen there
  let returning = null;

  function takeSkips(records) {
    for (const note of records || []) {
      if (note.first === null || note.last === null) continue; // left out: nothing is read
      readNotes.set(note.block, note);
      const from = note.shared ? note.first + 1 : note.first;
      if (from <= note.last) skippable.push({ hint: note.hint, from, last: note.last, note });
    }
  }
  takeSkips(data.notes);

  // the skipped note whose chunks hold chunk `index`
  function skippedHolding(index) {
    if (!skippingNotes || index < 0) return null;
    const holds = (note) => note !== chosenNote && note.from <= index && index <= note.last;
    return skippable.find(holds) || null;
  }

  // the chunk the page marks for chunk `index`: never a skipped note's text, whose time the
  // voice only passes on a move, but the hint before it (a note read without one: the chunk
  // before the note)
  function heard(index) {
    const note = skippedHolding(index);
    return note ? (note.hint ?? note.from - 1) : index;
  }

  // moves past the note being skipped at the voice's time; true if it moved
  function skipNote() {
    if (loaded < 0 || pending) return false;
    const time = bookTime();
    const index = chunkAt(time);
    for (const held of [chosenNote, skippedNote]) {
      if (held && (index < (held.hint ?? held.from) || index > held.last)) {
        if (held === chosenNote) chosenNote = null;
        else skippedNote = null;
      }
    }
    if (!skippingNotes || index < 0) return false;
    const note = skippable.find((each) => {
      if (each === chosenNote || index < (each.hint ?? each.from) || index > each.last) return false;
      const from = each.hint === null ? chunks[each.from][0] : chunks[each.hint][1];
      return time >= from && time < chunks[each.last][1] - 0.001;
    });
    // once only: a file shorter than its last chunk's end would take the move back
    if (!note || note === skippedNote) return false;
    skippedNote = note;
    announceNote(note.note);
    const [, end, c] = chunks[note.last];
    const playing = isPlaying();
    seek(c, end, playing, playing);
    return true;
  }

  // a jump; `chosen` when the person clicked a sentence of a note, its hint's too: that note
  // plays in full, and the skip goes on with the next one. It cancels the return of a note
  // played on its own, unless it is that note's own start, which brings `to`, the return
  function jumpedTo(index, chosen = false, to = null) {
    returning = to;
    const holds = (note) => (note.hint ?? note.from) <= index && index <= note.last;
    chosenNote = chosen ? skippable.find(holds) || null : null;
    skippedNote = null;
  }

  // ---- Play this footnote (#2315, spec #2294 decision 12) --------------------------------
  // With Skip footnotes on, the button beside a note in the strip, or a click on a sentence
  // of a note in the text, plays that note from its first text chunk, never its hint, and at
  // its last chunk's end the voice goes back to where the listener was and plays on, also
  // from a pause. Any move by the listener cancels the return, a pause does not; another
  // note asked for while one plays only takes its turn, and the place stays the listener's.
  function playNote(note) {
    // a place the player has not reached yet is the jump's under way; at the end of a file
    // it is a moment before, since a start at the very end plays the file from its beginning
    const time = pending ? pending.time : bookTime() - (audio.ended ? 0.1 : 0);
    const place = returning ?? { c: loaded, time, chosen: chosenNote };
    playFrom(note.first, true, true, { ...place, note });
  }

  // the note played on its own is over: back to the listener's place; true if it moved. Also
  // after `ended`, where the note's last chunk is the file's and may end a little early
  function returnFromNote() {
    if (!returning || pending) return false;
    const ended = audio.ended && !audio.seeking; // a seek just started leaves it true
    if (!ended && bookTime() < chunks[returning.note.last][1] - 0.001) return false;
    const { c, time, chosen } = returning;
    returning = null;
    chosenNote = chosen;
    skippedNote = null;
    highlight(heard(chunkAt(time)), time);
    seek(c, time, ended || isPlaying()); // an audio that ended is paused, not by the listener
    return true;
  }

  // the note whose hint or text chunk `index` is, if the audiobook reads it
  function readNoteHolding(index) {
    for (const note of readNotes.values()) {
      if ((note.hint ?? note.first) <= index && index <= note.last) return note;
    }
    return null;
  }

  // whether a step of the sentence keys to chunk `index` stays in the note chosen by a
  // click, its hint included: then it plays in full on (#2308)
  function inChosen(index) {
    const note = chosenNote;
    return note !== null && (note.hint ?? note.from) <= index && index <= note.last;
  }

  // Kept in a cookie for every document and the next start (#2308, spec #2294 decision 11;
  // PUT /api/v1/player/skip-footnotes). One request after the other, so the last change is
  // the one kept; one not kept is only not offered next time, nothing to tell.
  let skipSent = Promise.resolve();
  function setSkipping(on) {
    skippingNotes = on;
    if (skipSwitch) skipSwitch.checked = on;
    // the stylesheet hides a note's button with the switch off: its focus stays in the strip
    if (!on && document.activeElement?.closest(".strip-play")) stripList.focus();
    chosenNote = null;
    skippedNote = null;
    say(on ? tr("player.skip_on") : tr("player.skip_off"));
    update(); // on during a note's text: it is passed at once
    const body = json("PUT", { skip: on });
    skipSent = skipSent.then(() => send("/api/v1/player/skip-footnotes", body).catch(() => {}));
  }
  skipSwitch?.addEventListener("change", () => setSkipping(skipSwitch.checked));

  // ---- what is shown -------------------------------------------------------------------

  function showChapter(c) {
    // the title is the document's own words, in the text's language (D-291)
    const title = document.createElement("span");
    title.lang = text.lang;
    title.textContent = chapters[c].title;
    const number = { n: c + 1, total: chapters.length };
    const book = document.querySelector(".nowplaying b").textContent;
    const same = !title.textContent.trim() || title.textContent.trim() === book.trim();
    const position = tr("player.chapter_only", number);
    if (same) now.replaceChildren(position);
    else now.replaceChildren(tr("player.chapter", number), " ", title);
    focusChapter.lang = same ? document.documentElement.lang : text.lang;
    focusChapter.textContent = same ? position : title.textContent;
    for (const button of chapterButtons) {
      if (Number(button.dataset.chapter) === c) button.setAttribute("aria-current", "true");
      else button.removeAttribute("aria-current");
    }
  }

  // where the window's free height ends: at the pinned dock's top, else at its foot, or
  // higher, at the footnote strip's top while it is pinned above it (#2309)
  function dockTop() {
    const foot = bar.classList.contains("pinned")
      ? bar.getBoundingClientRect().top
      : window.innerHeight;
    if (!stripArea?.classList.contains("pinned")) return foot;
    return Math.min(foot, stripArea.getBoundingClientRect().top);
  }

  // ---- keeping the sentence being read in the middle (D-301, #2457, #2624) ---------------
  // While the page follows the voice, the sentence being read stands in the middle of the free
  // height. Every move goes through reveal(), and every change of the layout through
  // keepInView().

  // A chapter far from the window is not laid out (content-visibility, app.css): it stands as
  // a box of a guessed height, and a sentence in it still answers with a place counted from
  // the chapter's top, which lies in a later chapter's text (#2624). So nothing is measured
  // there: a move lays the chapter it goes to out first, one at a time, and a bar or a flag
  // in a chapter that is not laid out is hidden (linesOf).
  let laidOutChapter = null;
  function layOut(element) {
    const chapter = element.closest(".sheet-chapter");
    if (chapter === laidOutChapter) return;
    laidOutChapter?.classList.remove("laid-out");
    chapter?.classList.add("laid-out");
    laidOutChapter = chapter;
  }

  function isLaidOut(element) {
    return element.checkVisibility?.({ contentVisibilityAuto: true }) ?? true;
  }

  // where the sentence being read is seen: a note's sentence the footnote strip took out of
  // the text has no box (#2311), and the sentence holding the note's mark stands for it. Its
  // chapter is laid out here, before anyone measures it.
  function seenAt(element) {
    let seen = element;
    if (element && !element.getClientRects().length) {
      const note = noteRead(current);
      const mark = note ? chunks[note.show[1]] : null;
      const holder = mark ? document.getElementById(mark[3]) : null;
      seen = holder?.getClientRects().length ? holder : null;
    }
    if (seen) layOut(seen);
    return seen;
  }

  // an element taller than the window above the dock (a long code listing, #280) stands right
  // when its start shows, where the spoken notice is; any other when all of it shows
  function inView(element) {
    const box = element.getBoundingClientRect();
    if (box.height > dockTop()) return box.top >= 0 && box.top < dockTop();
    return box.top >= 0 && box.bottom <= dockTop();
  }

  // the page's scroll that brings `element` to its place: its middle to the middle of the
  // window above the dock, as near as the page's ends allow, or a tall one's start to the
  // window's top
  function aimAt(element) {
    const box = element.getBoundingClientRect();
    const by = box.height > dockTop() ? box.top - 8 : box.top + box.height / 2 - dockTop() / 2;
    const most = document.documentElement.scrollHeight - window.innerHeight;
    return Math.round(Math.max(0, Math.min(window.scrollY + by, most)));
  }

  // Within a line of its place a sentence stands right: short sentences on one line, or on the
  // next, leave the page still. With the page's own moves switched off, a jump to a sentence
  // that shows already moves nothing.
  function standsRight(element) {
    if (!scrolls) return inView(element);
    const line = parseFloat(getComputedStyle(text).lineHeight) || 30;
    return Math.abs(aimAt(element) - window.scrollY) <= line;
  }

  // The chapters around the one a move goes to are laid out as they come near, and their
  // guessed heights come true: the page may shift under the aim. So once the scroll has ended
  // and the page has laid itself out, the place is checked and, where the sentence does not
  // stand right, set again at once, a few times at most. A near step lands right and scrolls
  // once. A far one goes there at once: a smooth scroll would lay out every chapter on the way.
  const STILL = 3; // frames without a scroll: the layout has had its frame
  const ENDED = 12; // frames without a scroll short of the aim: the scroll stopped there
  const CORRECTIONS = 5;
  const FAR = 2; // windows
  function reveal(element, instant = false) {
    if (!element || !following) return;
    if (element === aim && settling && !instant) return; // on its way already
    aim = element;
    const seen = seenAt(element);
    if (!seen) return;
    let target = window.scrollY;
    if (!standsRight(seen)) {
      target = aimAt(seen);
      const far = Math.abs(target - window.scrollY) > FAR * window.innerHeight;
      window.scrollTo({ top: target, behavior: instant || far || reduced.matches ? "auto" : "smooth" });
    }
    settle(target);
  }

  function stopSettling() {
    cancelAnimationFrame(settling);
    settling = 0;
    aim = null;
  }

  function settle(target) {
    cancelAnimationFrame(settling);
    let last = window.scrollY;
    let still = 0;
    let corrections = 0;
    const step = () => {
      settling = 0;
      // a jump with the page's own moves switched off ends at its place, whatever is read since
      if (!following || (scrolls && aim !== marked)) return;
      if (window.scrollY !== last) {
        last = window.scrollY;
        still = 0;
      } else still += 1;
      const arrived = Math.abs(window.scrollY - target) < 1;
      if (still < (arrived ? STILL : ENDED)) {
        settling = requestAnimationFrame(step);
        return;
      }
      const seen = seenAt(aim);
      if (!seen || standsRight(seen) || corrections >= CORRECTIONS) {
        aim = null;
        return;
      }
      corrections += 1;
      target = aimAt(seen);
      window.scrollTo({ top: target, behavior: "auto" });
      last = window.scrollY;
      still = 0;
      settling = requestAnimationFrame(step);
    };
    settling = requestAnimationFrame(step);
  }

  // The pane, the strip, the window or the side panel changed: the text reflows, or the room
  // above the dock changes, and the sentence being read may leave the window. It comes back at
  // once, also while paused; a listener who scrolled away keeps their place.
  function keepInView() {
    if (keeping || !scrolls) return;
    keeping = requestAnimationFrame(() => {
      keeping = 0;
      if (focusing || !marked || settling) return; // a reveal under way checks its own end
      if (!following) return;
      const seen = seenAt(marked);
      if (seen && !inView(seen)) reveal(marked, true);
    });
  }

  // ---- the highlight (#392, #452) -------------------------------------------------------
  // The sentence being read is marked at once, plainly and without motion (D-709): the
  // stylesheet's `.now` on the sheet, and the stage's copy of it in Focus listening.

  // the sentence being read is told to screen readers only if the person switched that on
  // in Settings (#388); otherwise the highlight never speaks (D-300)
  function announce(element) {
    if (!reading || !element || audio.paused) return;
    toRegion(spoken(element));
    markTold = true;
  }
  // a sentence marked while the audio is paused, before a start from there (a jump, Play
  // this footnote, a pane item, Play), is told when the audio starts, as the highlight does
  // not mark it again then (#2462, #2458); one told already is not told again
  audio.addEventListener("play", () => {
    if (!markTold && marked && !hintOfSkipped(current)) announce(marked);
  });

  // A text just told takes the place of the one before, but a skipped note's stays beside the
  // next one, which can follow within a frame: a text replaced at once may never be spoken.
  let noteTold = false; // the last text told is a skipped note's
  function toRegion(said, isNote = false) {
    if (noteTold) reading.append(" ", said);
    else reading.replaceChildren(said);
    noteTold = isNote;
  }

  // The text of a note the skip moves past, with its number, at that moment, also while the
  // audio is paused (#2316, spec #2294 decision 25). The voice reads none of it, so it is told
  // as printed: without what the page adds of the voice's readings, and the mark printed
  // before it, which the label in front names.
  function announceNote(note) {
    const drawn = stripItems.get(note.block)?.querySelector(".strip-note");
    if (!reading || !drawn) return;
    const copy = drawn.cloneNode(true);
    for (const aside of copy.querySelectorAll(".visually-hidden")) aside.remove();
    let printed = copy.textContent.trim();
    if (note.mark && printed.startsWith(note.mark)) {
      printed = printed.slice(note.mark.length).replace(/^[.)](?=\s)/, "").trim();
    }
    const words = document.createElement("span");
    words.lang = text.lang; // the document's own words (D-291)
    words.textContent = printed;
    const said = document.createElement("span");
    const label = note.number
      ? tr("player.skipped_note", { n: note.number })
      : tr("player.skipped_note_unnumbered");
    said.append(label, " ", words);
    toRegion(said, true);
  }

  // whether chunk `index` reads the hint of a note the skip is about to move past: its
  // sentence on the page is the note's own, told whole at the skip (#2316)
  function hintOfSkipped(index) {
    if (!skippingNotes) return false;
    return skippable.some((each) => each !== chosenNote && each.hint === index);
  }

  // a sentence's text for the region, which is outside the sheet and so in the interface's
  // language: named as the document's (D-291), and what the page adds to it, as a notice
  // box's label, in the language the sheet names (#2402). Without a notice box's "Shown
  // beside" button (#2300) and its drawn formula, whose letters are no words (#2474).
  function spoken(element) {
    const said = document.createElement("span");
    said.lang = text.lang;
    const pieces = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
    while (pieces.nextNode()) {
      const { data: words, parentElement: holder } = pieces.currentNode;
      if (holder.closest(".shown-beside, .math-box")) continue;
      const { lang } = holder.closest("[lang]");
      if (lang === text.lang) {
        said.append(words);
        continue;
      }
      const added = document.createElement("span");
      added.lang = lang;
      added.textContent = words;
      said.append(added);
    }
    return said;
  }

  // `time` is the book's time the voice stands at, by default the chunk's start: the figures
  // pane shows what was reached by then, also an item no chunk reads, after the last chunk,
  // and the footnote strip the notes of the last sentence with a mark reached by then
  function highlight(index, time = index < 0 ? -Infinity : chunks[index][0]) {
    showItems(time);
    showNotes(time, index);
    if (index === current) return;
    const element = index < 0 ? null : document.getElementById(chunks[index][3]);
    current = index;
    if (element === marked) return; // empty spans share their sentence's element
    if (marked) {
      // a sentence heard keeps no mark (D-720)
      marked.classList.remove("now");
      marked.removeAttribute("aria-current");
    }
    marked = element;
    markTold = false;
    stage();
    if (marked) {
      marked.classList.add("now");
      marked.setAttribute("aria-current", "true");
      if (!hintOfSkipped(index)) announce(marked);
      if (scrolls && !selecting) reveal(marked);
    }
    placeBars();
    captureState();
  }

  function update() {
    // while a file loads, its time is still 0, and while a jump waits for the seek before
    // it, the time is that seek's: the jump's own highlight stands
    if (loaded < 0 || pending) return;
    if (returnFromNote() || skipNote()) return; // the move draws its own place
    const time = bookTime();
    highlight(heard(chunkAt(time)), time);
    passItems(time);
    showTime(time);
    fetchPictures();
  }

  // ---- the dock's clock and timeline (#393) ----------------------------------------------

  function clockOf(seconds) {
    const whole = Math.max(0, Math.floor(seconds));
    const hours = Math.floor(whole / 3600);
    const minutes = Math.floor((whole % 3600) / 60);
    const secs = String(whole % 60).padStart(2, "0");
    return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${secs}` : `${minutes}:${secs}`;
  }

  let shownSecond = -1;
  let dragging = false; // the person holds the timeline: it shows their time, not the voice's

  function showTime(time, force = false) {
    if (dragging && !force) return;
    const second = Math.floor(time);
    const share = Number(timeline.max) > 0 ? (time / Number(timeline.max)) * 100 : 0;
    timeline.style.setProperty("--fill", `${Math.min(Math.max(share, 0), 100)}%`);
    if (second === shownSecond && !force) return;
    shownSecond = second;
    const said = tr("player.time_of", { time: clockOf(time), total });
    clock.textContent = said;
    timeline.value = String(time);
    timeline.setAttribute("aria-valuetext", said);
  }

  function tick() {
    checkStallProgress();
    update();
    if (!audio.paused && !pending && loaded >= 0) keep(loaded, bookTime(), false);
    frame = audio.paused ? 0 : requestAnimationFrame(tick);
  }

  // ---- moving ----------------------------------------------------------------------------

  // put the audio at `time` on the book's timeline, in chapter `c`; start it if `start`.
  // `onward`: the voice goes on there by itself, so what it reaches still gives its cue
  function seek(c, time, start, onward = false) {
    clearStallWatch();
    if (start) holdPause = false;
    if (!onward) passed = showsAt(time);
    if (start && !onward) readyTones();
    const target = chapters[c];
    const at = Math.max(0, time - target.offset);
    const go = (begin) => {
      if (begin) watchSeekStall(at);
      ownSeek = true;
      audio.currentTime = at;
      if (begin) audio.play().catch(() => {});
      update();
    };
    if (loaded !== c) showChapter(c);
    // a jump made while another file is still loading, or another seek still runs, replaces
    // that jump
    if (pending) audio.removeEventListener(pending.event, pending.run);
    pending = null;
    const src = source(c);
    loaded = c;
    // one seek at a time: Linux WebKit loses the place of a seek started while another one
    // still runs and ends at 0, with nothing marked (#720), and now and then one given
    // before it knows the file (#2518)
    const there = audio.getAttribute("src") === src;
    const event =
      !there || audio.readyState < 1 ? "loadedmetadata" : audio.seeking ? "seeked" : "";
    if (!event) {
      go(start);
      return;
    }
    const waiting = {
      event,
      time,
      start, // a press of Pause may still take it back (#2518)
      run: () => {
        pending = null;
        go(waiting.start);
      },
    };
    pending = waiting;
    audio.addEventListener(event, waiting.run, { once: true });
    if (!there) audio.src = src;
    // a file that stopped loading before it was known (an error) is asked for again
    else if (event === "loadedmetadata" && audio.networkState !== audio.NETWORK_LOADING) {
      audio.load();
    }
  }

  // `chosen`: a click on that sentence, which plays a skipped note's text it is in (#2307);
  // `to`: where the voice goes back to after that note (#2315), and a text the listener
  // scrolled away from the reading stays where it is
  function playFrom(index, start, chosen = false, to = null) {
    if (index < 0 || index >= chunks.length) return;
    jumped();
    if (!to) followAgain();
    const [time, , c] = chunks[index];
    jumpedTo(index, chosen, to);
    highlight(heard(index));
    seek(c, time, start);
    reveal(marked);
    keep(c, time);
  }

  // ---- the listening position (#153) ---------------------------------------------------
  // kept by the server in the document's working folder, so the next run of sci2audio
  // (on another port, where the browser's storage starts empty) can offer to continue.
  // A failed save says nothing: the reading goes on (D-300).
  const SAVE_EVERY = 5000; // ms while playing
  const position = `/api/v1/documents/${encodeURIComponent(data.document)}/position`;

  function keep(c = loaded, time = bookTime(), force = true) {
    if (c < 0 || !data.audiobook) return;
    // a note played on its own is no place to continue from: the listener's is (#2315)
    if (returning) ({ c, time } = returning);
    touched = true;
    if (!force && performance.now() - savedAt < SAVE_EVERY) return;
    // the audiobook this page shows: a save from a page left open over a new audiobook
    // is refused (409), never written into the new one
    const body = JSON.stringify(where(c, Math.max(0, time)));
    // when the audio ends, `pause` and `ended` both keep the same place: one save is enough
    if (body === lastSent) return;
    savedAt = performance.now();
    lastSent = body;
    const failed = () => {
      if (lastSent === body) lastSent = ""; // the next save of this place tries again
    };
    fetch(position, {
      method: "POST",
      credentials: "same-origin",
      keepalive: true, // also when the page is going away
      headers: { "content-type": "application/json" },
      body,
    })
      .then((response) => {
        if (response.status >= 500) failed(); // a refusal (4xx) would be refused again
      })
      .catch(failed);
  }

  // the chapter's index in the document and the time inside it go with it (#726): a chapter
  // added before this one since the page was drawn moves its place, not these
  function where(c, time) {
    const body = { chapter: c, time, audiobook: data.audiobook };
    const index = chapters[c] && chapters[c].index;
    if (Number.isInteger(index)) {
      body.index = index;
      body.within = Math.max(0, time - chapters[c].start);
    }
    return body;
  }

  function keepIfTouched() {
    if (!data.audiobook) return;
    if (touched && loaded >= 0 && !pending) keep();
  }

  function chapterOfCurrent() {
    return current >= 0 ? chunks[current][2] : Math.max(loaded, 0);
  }

  function toChapter(c, start) {
    const target = Math.min(Math.max(c, 0), chapters.length - 1);
    playFrom(chapters[target].first, start);
    say(`${tr("player.chapter", { n: target + 1, total: chapters.length })} ${chapters[target].title}`);
  }

  // ---- controls --------------------------------------------------------------------------

  let chapterButtons = [...document.querySelectorAll(".chapter-button")];

  play.addEventListener("click", () => {
    touched = true;
    const starts = !isPlaying() && !saysPause;
    if (loaded < 0) seek(0, chapters[0].start, true);
    else if (pending?.start) {
      // a jump that starts the voice once its file is in, or the seek before it has ended: a
      // press does what the button says. A new file pauses the audio without a pause event,
      // so the button still says Pause where the voice played, and a press of it started the
      // voice instead (#2518)
      if (!saysPause) return;
      pending.start = false;
      pauseAudio();
    } else if (audio.paused || holdPause) {
      const wasPlaying = !audio.paused;
      holdPause = false;
      readyTones();
      audio.play().catch(() => {});
      if (wasPlaying) showPlaying(true);
    } else pauseAudio();
    // a start brings a listener who scrolled away back to the reading (#2624)
    if (starts && scrolls) {
      followAgain();
      reveal(marked);
    }
  });
  // next and previous step by sentence, never into the middle of a cut one (#480), and with
  // Skip footnotes on never into a skipped note's text: Next from its hint goes to the first
  // sentence after the note, Previous from there to the hint (#2308, spec #2294 decision 12)
  document.getElementById("next-sentence").addEventListener("click", () => {
    let next = current + 1;
    while (next < chunks.length && (firstOf[next] !== next || skippedHolding(next))) next++;
    if (next >= chunks.length) {
      // the last sentence; a note ending the book is passed back to the one before it
      next = chunks.length - 1;
      while (next > 0 && skippedHolding(next)) next--;
      next = firstOf[next];
    }
    playFrom(next, isPlaying(), inChosen(next));
  });
  document.getElementById("previous-sentence").addEventListener("click", () => {
    const start = current >= 0 ? firstOf[current] : -1;
    // a step still waiting for the seek before it is where the voice is: the audio's time
    // is that older seek's, and quick presses would restart a sentence (#2486)
    const time = pending ? pending.time : bookTime();
    const into = start >= 0 ? time - chunks[start][0] : 0;
    const playing = isPlaying();
    let target = playing && into > RESTART_AFTER ? start : start - 1;
    while (target > 0 && skippedHolding(target)) target--;
    target = target >= 0 ? firstOf[target] : 0;
    playFrom(target, playing, inChosen(target));
  });
  function chapterButton(button) {
    button.addEventListener("click", () => toChapter(Number(button.dataset.chapter), true));
  }
  chapterButtons.forEach(chapterButton);

  // the timeline: a move by pointer or keys goes to that time, in its chapter (#393)
  timeline.addEventListener("input", () => {
    dragging = true;
    const time = Number(timeline.value);
    clock.textContent = tr("player.time_of", { time: clockOf(time), total });
    timeline.style.setProperty("--fill", `${(time / Number(timeline.max)) * 100}%`);
  });
  function moveTo(to) {
    dragging = false;
    const time = Math.min(Math.max(to, 0), Number(timeline.max));
    timeline.value = String(time);
    const c = chapterAt(time);
    followAgain();
    jumped();
    jumpedTo(-1);
    highlight(heard(chunkAt(time)), time);
    seek(c, time, isPlaying());
    reveal(marked);
    keep(c, time);
    showTime(time, true);
  }
  timeline.addEventListener("change", () => moveTo(Number(timeline.value)));
  // the keys move 5 s (30 s by page), and Home and End reach both ends: the slider takes
  // any time, so the voice's own time and the book's end are never rounded to a step
  timeline.addEventListener("keydown", (event) => {
    const by = { ArrowRight: 5, ArrowUp: 5, ArrowLeft: -5, ArrowDown: -5, PageUp: 30, PageDown: -30 };
    let to = null;
    if (event.key in by) to = Number(timeline.value) + by[event.key];
    else if (event.key === "Home") to = 0;
    else if (event.key === "End") to = Number(timeline.max);
    if (to === null || event.altKey || event.ctrlKey || event.metaKey) return;
    event.preventDefault();
    moveTo(to);
  });

  // a figure that can't be shown (gone, or the reader stopped) leaves only its notice (#293)
  function figuresIn(root) {
    for (const figure of root.querySelectorAll("img.figure")) {
      const hide = () => { figure.hidden = true; };
      figure.addEventListener("error", hide);
      // failed before this ran; one whose address is held back (#2461) has not started
      if (figure.getAttribute("src") && figure.complete && figure.naturalWidth === 0) hide();
    }
  }
  figuresIn(text);
  if (paneList) figuresIn(paneList);

  // an EPUB's formula drawn (#2474, decision 9): one wider than its box scrolls sideways in
  // it, and the box takes a Tab stop only while it does, so the keyboard can scroll it and a
  // formula that fits adds none. Measured whenever a box changes size (shown at last, its item
  // no longer hidden, the pane resized), for a chapter that arrives, and once the fonts are in
  let mathWatch = null;
  function fitMaths(box) {
    if (box.scrollWidth > box.clientWidth + 1) box.setAttribute("tabindex", "0");
    else box.removeAttribute("tabindex");
  }
  function watchMaths(root) {
    if (!mathWatch && window.ResizeObserver) {
      mathWatch = new ResizeObserver((entries) => entries.forEach((entry) => fitMaths(entry.target)));
    }
    for (const box of root.querySelectorAll(".math-box")) {
      fitMaths(box);
      mathWatch?.observe(box);
    }
  }
  // A Markdown file's TeX drawn with KaTeX (#2475, decisions 6 to 9): the server hands each
  // formula's TeX in the `data-tex` of an empty, hidden box and shows the TeX as before.
  // Drawn, the box shows and the TeX goes into the fold waiting hidden before it; any error,
  // or KaTeX not loaded, leaves the page as it came, with nothing in red. renderToString,
  // not render: KaTeX sets `style` attributes (the arrow of \vec), which the CSP refuses as
  // markup, so each is moved to a data attribute and set through the CSSOM instead.
  const TEX_LIMIT = 10000; // characters; longer TeX is not tried
  function texOptions() {
    return {
      displayMode: true,
      throwOnError: true,
      strict: false,
      maxSize: 10,
      maxExpand: 200,
      // a link, picture or raw HTML stays TeX: throwing keeps the text, where `false` would
      // print the command's name in red
      trust: () => { throw new Error("not drawn"); },
      // a fresh object each time: \gdef in one formula never reaches the next
      macros: { "\\label": "\\@firstoftwo{}{#1}" }, // TeX prints no \label
    };
  }
  // KaTeX's fonts, asked for all at once when the first formula is drawn: a formula's item
  // is hidden until the voice reaches it, and fonts asked for only then would reflow the
  // pane under a listener who scrolled it. They come from this server, 296 KB in all.
  // WebKit runs this deferred script without waiting for a stylesheet still on its way, and on
  // Linux may list the sheet's faces only after its load event: so the page is asked for them
  // again until it has them, for 5 s from the drawing and again from that event (#2646).
  let texFonts = false;
  function loadTexFonts() {
    if (texFonts || !document.fonts) return;
    texFonts = true;
    const ask = (tries) => {
      const faces = [...document.fonts].filter((face) =>
        face.family.replace(/["']/g, "").startsWith("KaTeX_")
      );
      for (const face of faces) face.load().catch(() => {});
      if (!faces.length && tries > 0) setTimeout(ask, 50, tries - 1);
    };
    ask(100);
    const sheet = document.querySelector('link[href$="katex.min.css"]');
    sheet?.addEventListener("load", () => ask(100), { once: true });
  }
  function drawTex(root) {
    if (!root || !window.katex) return;
    for (const box of root.querySelectorAll(".math-box[data-tex]")) {
      const tex = box.dataset.tex;
      box.removeAttribute("data-tex");
      if (tex.length > TEX_LIMIT) continue;
      let markup;
      try {
        markup = window.katex.renderToString(tex, texOptions());
      } catch {
        continue;
      }
      const holder = box.firstElementChild;
      holder.innerHTML = markup.replace(/(\s)style=(?=")/g, "$1data-style=");
      for (const styled of holder.querySelectorAll("[data-style]")) {
        styled.style.cssText = styled.dataset.style;
        styled.removeAttribute("data-style");
      }
      box.hidden = false;
      loadTexFonts();
      const fold = box.nextElementSibling;
      const printed = fold?.nextElementSibling;
      if (fold?.matches("details[hidden]") && printed?.matches("p.printed")) {
        fold.append(printed);
        fold.hidden = false;
      }
    }
  }
  drawTex(text);
  drawTex(paneList);
  watchMaths(text);
  if (paneList) watchMaths(paneList);
  document.fonts?.ready.then(() => {
    for (const box of text.querySelectorAll(".math-box")) fitMaths(box);
    for (const box of paneList?.querySelectorAll(".math-box") ?? []) fitMaths(box);
  });
  // the arrows scroll the box that has the focus by the page itself: WebKit on macOS scrolls
  // no box of a page by them, so there a formula wider than its box stayed cut off for the
  // keyboard (#2533). 40 px a press, as Chromium's own step.
  document.addEventListener("keydown", (event) => {
    if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    if (!(event.target instanceof Element) || !event.target.matches(".math-box[tabindex]")) return;
    event.preventDefault();
    event.target.scrollBy({ left: event.key === "ArrowRight" ? 40 : -40 });
  });

  // a click (or a screen reader's Enter) on a sentence plays from it (D-298)
  text.addEventListener("click", (event) => {
    if (event.target.closest("summary, details")) return;
    const shown = event.target.closest(".shown-beside");
    if (shown) {
      front(Number(shown.dataset.block)); // brings its item to the pane, and plays nothing
      return;
    }
    // a footnote's number while the strip is shown brings its note there and plays nothing;
    // while it is minimised the number is text of its sentence, as before (#2311)
    const number = event.target.closest(".note-mark");
    if (number && stripArea && !stripArea.classList.contains("minimised")) {
      showNote(Number(number.dataset.note));
      return;
    }
    const selection = window.getSelection();
    if (selection && !selection.isCollapsed) return; // the person is selecting text
    // an item skipped silently is no sentence: it plays from the next one, as its item in
    // the pane does (#2328)
    const silent = event.target.closest(".notice.silent");
    if (silent) {
      playFrom(itemChunk(Number(silent.dataset.block)), true);
      return;
    }
    const sentence = event.target.closest(".s[data-chunk]");
    if (!sentence) return;
    const index = Number(sentence.dataset.chunk);
    // with Skip footnotes on, a note's sentence plays that note and returns (#2315); while
    // the note plays, a click on it is a move as any other: it plays on from there
    const note = skippingNotes ? readNoteHolding(index) : null;
    if (note && note !== returning?.note) playNote(note);
    else playFrom(index, true, true);
  });

  stripList?.addEventListener("click", (event) => {
    const item = event.target.closest(".strip-play")?.closest(".strip-item");
    const note = item && readNotes.get(Number(item.dataset.block));
    if (note) playNote(note);
  });

  // the chunk a click on a pane item plays from: its placed event's (#2298, spec #2294
  // decision 5). An item no chunk reads after its chapter's last chunk shows only once that
  // chunk ends, so it plays from the first chunk heard after it, in the next chapter, where
  // the pane still shows it; at the book's end, from its event's chunk
  function itemChunk(block) {
    const event =
      shows.find((show) => show[2] === block && show[3] === "placed") ||
      shows.find((show) => show[2] === block);
    if (!event) return -1;
    const [at, chunk] = event;
    if (!chunks[chunk] || chunks[chunk][0] >= at - 0.0005) return chunk;
    const next = chunkAt(at - 0.001) + 1;
    return next < chunks.length ? firstOf[next] : chunk;
  }

  // a click or Enter on a pane item plays from its place, as on a sentence (#2298); its
  // Enlarge button shows it over the window (#2303)
  paneList?.addEventListener("click", (event) => {
    const large = event.target.closest(".pane-enlarge");
    if (large) {
      enlarge(large);
      return;
    }
    // its Capture button opens its menu (#2470)
    const capturing = event.target.closest(".pane-capture");
    if (capturing) {
      itemMenu?.pressed(capturing);
      return;
    }
    const button = event.target.closest(".pane-play");
    const item = button?.closest(".pane-item");
    if (item) playFrom(itemChunk(Number(item.dataset.block)), true);
  });
  paneList?.addEventListener("keydown", (event) => {
    const capturing = event.target instanceof Element ? event.target.closest(".pane-capture") : null;
    if (capturing) itemMenu?.keyed(capturing, event);
  });

  // ---- an item enlarged over the window (#2303, spec #2294 decision 5) -------------------
  // A modal dialog, as the shortcuts sheet (app.js), filled with a copy of the item: its
  // name as the title, its pictures as large as the window lets them be, its code and
  // printed text uncut (the pane's clamp is the pane's own) and its caption. A copy, so the
  // pane keeps its item and no id is drawn twice. The voice goes on; the keys stand still
  // while a dialog is open (below); Esc or Close shuts it and the focus goes back.
  const enlarged = document.getElementById("enlarged");
  const enlargedTitle = document.getElementById("enlarged-title");
  const enlargedBody = document.getElementById("enlarged-body");
  const enlargedClose = document.getElementById("enlarged-close");
  const canEnlarge = Boolean(enlarged && typeof enlarged.showModal === "function");
  let enlargedFrom = null; // the Enlarge button the dialog goes back to
  // a picture fills the width up to the height the window leaves (app.css): it needs its
  // shape, from the drawn size of a PDF crop, or once loaded for a picture of unknown size
  function shaped(image) {
    const ratio = () => {
      const width = image.naturalWidth || Number(image.getAttribute("width"));
      const height = image.naturalHeight || Number(image.getAttribute("height"));
      if (width > 0 && height > 0) image.style.setProperty("--ratio", String(width / height));
    };
    ratio();
    image.addEventListener("load", ratio);
    return image;
  }
  function enlarge(button) {
    const item = button.closest(".pane-item");
    if (!canEnlarge || !item || enlarged.open) return;
    const heading = item.querySelector(".pane-name");
    enlargedTitle.textContent = item.querySelector(".pane-play > span")?.textContent ?? "";
    if (heading?.lang) enlargedTitle.lang = heading.lang;
    else enlargedTitle.removeAttribute("lang");
    const parts = [];
    for (const image of item.querySelectorAll(".pane-play img.figure")) {
      if (image.hidden) continue; // could not be shown in the pane either (#293)
      const copy = image.cloneNode(false);
      copy.removeAttribute("loading");
      if (copy.dataset.src) {
        copy.src = copy.dataset.src; // not asked for in the pane yet (#2461)
        copy.removeAttribute("data-src");
      }
      parts.push(shaped(copy));
    }
    for (const part of item.children) {
      // nor its Capture button, menu and flags (#2470)
      if (part === heading || part === button || part.matches(".pane-capture, .pane-held, [role='menu']")) continue;
      parts.push(part.cloneNode(true));
    }
    for (const part of parts) {
      part.removeAttribute("id");
      for (const named of part.querySelectorAll("[id]")) named.removeAttribute("id");
    }
    enlargedBody.replaceChildren(...parts);
    // a drawn formula's box scrolls no more there: the window's body does (#2474)
    for (const box of enlargedBody.querySelectorAll(".math-box[tabindex]")) box.removeAttribute("tabindex");
    enlargedBody.scrollTop = 0;
    enlargedFrom = button;
    enlarged.showModal();
  }
  if (canEnlarge) {
    enlargedClose.addEventListener("click", () => enlarged.close());
    enlarged.addEventListener("close", () => {
      const from = enlargedFrom;
      enlargedFrom = null;
      enlargedBody.replaceChildren();
      if (from?.isConnected && !from.closest("[hidden]")) from.focus();
      else paneList?.focus(); // its item went while it was open
    });
  }

  // ---- speed (#152, #651) ---------------------------------------------------------------
  // a new file resets `playbackRate` to `defaultPlaybackRate`, so both are set: the speed
  // stays across the chapters' files, jumps and the M4B; the voice keeps its pitch. The dock
  // shows it on a button that opens the usual speeds and the speed field (app.js); the speed
  // chosen is kept for the next Listen page in a cookie (PUT /api/v1/player/speed).
  const speedPanel = document.getElementById("speed-panel");
  const speedNow = document.getElementById("speed-now");
  const presets = speedPanel.querySelectorAll("button[data-speed]");
  const speedSaid = (value) => tr("listen.speed_value", { value: speedText(value) });
  let keepSpeed = 0; // the timer that keeps the speed once the person stops changing it
  const playerSpeed = speedField(speedPanel.querySelector(".speed-field"), speedSaid, (value) => {
    applySpeed(value);
    clearTimeout(keepSpeed);
    keepSpeed = setTimeout(() => {
      // a speed not kept is only not offered next time: nothing to tell the person
      send("/api/v1/player/speed", json("PUT", { speed: value })).catch(() => {});
    }, 500);
  });
  function applySpeed(value) {
    audio.preservesPitch = true;
    if ("webkitPreservesPitch" in audio) audio.webkitPreservesPitch = true;
    if ("mozPreservesPitch" in audio) audio.mozPreservesPitch = true;
    audio.defaultPlaybackRate = value;
    audio.playbackRate = value;
    speedNow.textContent = speedSaid(value);
    for (const preset of presets) {
      preset.setAttribute("aria-pressed", String(Number(preset.dataset.speed) === value));
    }
  }
  audio.addEventListener("loadedmetadata", () => applySpeed(playerSpeed.value));
  applySpeed(playerSpeed.value);
  for (const preset of presets) {
    preset.addEventListener("click", () => playerSpeed.set(Number(preset.dataset.speed), true));
    preset.disabled = false; // drawn disabled (#350)
  }

  // the panel opens above the button; a keyboard opens it with the focus in the field, a
  // pointer leaves the focus on the button (a touch screen's keyboard stays away). Esc, a
  // click elsewhere or the focus leaving it closes it.
  function showSpeedPanel(open, focus) {
    speedPanel.hidden = !open;
    speed.setAttribute("aria-expanded", String(open));
    placeSpeedPanel();
    if (open && focus) document.getElementById("speed-exact").focus();
  }
  // a narrow window may put the button near its left edge: the panel moves right to stay in
  function placeSpeedPanel() {
    speedPanel.style.right = "";
    if (speedPanel.hidden) return;
    const left = speedPanel.getBoundingClientRect().left;
    if (left < 8) speedPanel.style.right = `${left - 8}px`;
  }
  window.addEventListener("resize", placeSpeedPanel);
  speed.addEventListener("click", (event) => showSpeedPanel(speedPanel.hidden, event.detail === 0));
  speed.disabled = false;
  const speedMenu = speed.parentElement;
  // Esc from anywhere while the panel is open: Safari gives a clicked button no focus, so
  // after a click on the speed button or a preset the focus is not in the menu (#699)
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || speedPanel.hidden) return;
    event.preventDefault(); // Esc closes the panel only, and leaves Focus listening on
    showSpeedPanel(false);
    speed.focus();
  });
  // a press inside the menu keeps it open: Safari's mousedown on a button there moves the
  // focus out to the page, and closing then lost the button's click (#699)
  let pressedInside = false;
  document.addEventListener("pointerdown", (event) => {
    pressedInside = speedMenu.contains(event.target);
    if (!speedPanel.hidden && !pressedInside) showSpeedPanel(false);
  });
  document.addEventListener("pointerup", () => {
    pressedInside = false;
  });
  speedMenu.addEventListener("focusout", (event) => {
    if (pressedInside) return;
    if (event.relatedTarget && !speedMenu.contains(event.relatedTarget)) showSpeedPanel(false);
  });

  // ---- Focus listening (#394, DESIGN.md "Focus") ------------------------------------------
  // A mode of this page with no address of its own: the rail, the sheet and the panel give
  // way to the stage, which shows the sentence being read between its neighbours, copied
  // from the sheet's own elements (with their marks); the dock and the voice go on.
  const focusView = document.getElementById("focus-view");
  const focusOn = document.getElementById("focus-on");
  const focusOff = document.getElementById("focus-off");
  const focusPrevious = document.getElementById("focus-prev");
  const focusNow = document.getElementById("focus-now");
  const focusNext = document.getElementById("focus-next");
  const focusChapter = document.getElementById("focus-chapter");
  let order = [...new Set(chunks.map((chunk) => chunk[3]))]; // sentences in reading order
  let place = new Map(order.map((id, at) => [id, at]));

  function copy(id) {
    const element = id ? document.getElementById(id) : null;
    if (!element) return [];
    // a spoken notice: its words, without the icon or the text found in the file
    const words = element.classList.contains("notice") ? element.querySelector("p > span") : element;
    return [...(words || element).childNodes].map((node) => node.cloneNode(true));
  }

  function stage() {
    if (!focusing) return;
    const id = marked ? marked.id : order[0];
    const at = place.get(id) ?? 0;
    focusPrevious.replaceChildren(...copy(order[at - 1]));
    focusNow.replaceChildren(...copy(id));
    focusNext.replaceChildren(...copy(order[at + 1]));
    placeBars();
  }

  // ---- the bar beside the sentence being read (D-724) ------------------------------------
  // The fill alone is too pale to be told apart by colour (below 3:1), so a bar in the margin
  // marks the lines the sentence stands on: on the sheet in its left padding, in Focus left of
  // the sentence. It is placed from the sentence's own line boxes, again whenever the mark
  // moves or the text reflows (width, fonts), and hidden while nothing shown is marked.
  const sheet = document.querySelector(".sheet");
  const sheetBar = document.getElementById("now-bar");
  const focusBar = document.getElementById("focus-bar");

  // the line boxes an element stands on, as drawn; none in a chapter not laid out, whose
  // return to the window draws the bar and the flags again
  function linesOf(element) {
    if (!element || !isLaidOut(element)) return [];
    return [...element.getClientRects()].filter((r) => r.width && r.height);
  }

  function placeBar(bar, element, box, left) {
    if (!bar) return;
    const lines = linesOf(element);
    if (!lines.length) {
      bar.hidden = true;
      return;
    }
    const top = Math.min(...lines.map((r) => r.top));
    const bottom = Math.max(...lines.map((r) => r.bottom));
    const at = box.getBoundingClientRect();
    bar.style.top = `${top - at.top - box.clientTop}px`;
    bar.style.height = `${bottom - top}px`;
    bar.style.left = `${left(lines) - at.left - box.clientLeft - 12}px`;
    bar.hidden = false;
  }

  let barFrame = 0;
  function placeBars() {
    if (barFrame) return;
    barFrame = requestAnimationFrame(() => {
      barFrame = 0;
      // on the sheet: 12 px left of the text column, whatever the sentence's first line does
      placeBar(sheetBar, focusing ? null : marked, sheet, () => text.getBoundingClientRect().left);
      // in Focus: 12 px left of the sentence's leftmost line (the stage centres it)
      const now = focusing && focusNow.textContent.trim() ? focusNow : null;
      placeBar(focusBar, now, focusBar?.parentElement, (lines) => Math.min(...lines.map((r) => r.left)));
      placeFlags();
    });
  }
  if (window.ResizeObserver) {
    const watch = new ResizeObserver(placeBars);
    watch.observe(text);
    if (focusBar) watch.observe(focusBar.parentElement);
    // a column of another width reflows the text: the pane or the side panel moved, the
    // window changed (#2457). A change of its height alone is a chapter laid out as the page
    // scrolls, which a reveal under way checks itself.
    let width = text.getBoundingClientRect().width;
    new ResizeObserver(() => {
      const now = text.getBoundingClientRect().width;
      if (Math.abs(now - width) < 0.5) return;
      width = now;
      keepInView();
    }).observe(text);
  }
  // a chapter far from the window is laid out again once it comes near (content-visibility)
  const laidOut = (chapter) => chapter.addEventListener("contentvisibilityautostatechange", placeBars);
  text.querySelectorAll(".sheet-chapter").forEach(laidOut);
  window.addEventListener("resize", placeBars);
  document.fonts?.ready.then(placeBars);

  // ---- captures (#397, ADR-008) ---------------------------------------------------------
  // N, Q, C and M (or the dock's four keys) capture a note, a quote, a card or a mark at the
  // sentence being read. A quote and a mark are saved at once while the voice goes on, with
  // a short sound and a toast whose Undo takes them back; pressed again on the same sentence
  // they are removed. A note and a card pause the voice and open a box in the panel (on the
  // sentence's note or card if it has one): a card's front is the sentence as printed, shown
  // and never edited (D-57), its back what the person types (#1691). The server keeps them
  // in the working folder and places each in
  // this audiobook; the page draws a flag per type at the sheet edge beside its sentence, a
  // tick per type above the timeline and a row in the panel. The highlighter colours stand
  // only on those flags and ticks (DESIGN.md, the Highlighter Rule).
  const KINDS = ["note", "quote", "card", "mark"]; // the dock's order
  const BOXED = ["note", "card"]; // the kinds that open a box for the person's text
  const captureButtons = Object.fromEntries(KINDS.map((kind) => [kind, document.getElementById(`capture-${kind}`)]));
  const captureList = document.getElementById("capture-list");
  const capturesTab = document.getElementById("tab-captures");
  const capturesEmpty = document.getElementById("captures-empty");
  const composerBox = document.getElementById("capture-composer");
  const flags = document.getElementById("capture-flags");
  const focusFlags = document.getElementById("focus-flags");
  const captureTicks = document.getElementById("capture-ticks");
  const toast = document.getElementById("capture-toast");
  const toastFlag = document.getElementById("capture-toast-flag");
  const toastSaid = document.getElementById("capture-said");
  const undoButton = document.getElementById("capture-undo");
  // this document's item on the rail's shelf, whose flags and counts follow the captures (#962)
  const shelfItem = document.querySelector(".shelf a[aria-current='page']");
  const capturesUrl = `/api/v1/documents/${encodeURIComponent(data.document)}/captures`;
  const capturesOff = data.captures_off || ""; // a file this version can't read: hands off
  // why a key captures nothing; `unsaved`: the markers' carry-over could not be written (#910)
  const offSaid = { markers: "error.markers-not-carried", unsaved: "error.captures-not-saved" };
  const sounding = document.getElementById("listen")?.dataset.sounds === "on"; // Settings (#397)
  const CAPTURE_BACK = 1.2; // seconds into a sentence in which a key takes the one that just ended
  const TOAST_FOR = 60000; // ms the toast's Undo stays
  // Hz: a capture's as the design's prototype, and lower, for an item skipped silently (#2341)
  const TONES = { note: 660, quote: 880, card: 770, mark: 990, silent: 440 };
  let captures = data.captures || []; // {id, type, sentence, text, chunk, state}, in reading order
  let undo = null; // what the toast's Undo does
  let toastTimer = 0;
  let editing = null; // the note or card whose box is open in its row
  let removing = null; // the note or card whose removal is on its way: its box takes no typing
  let composing = null; // a new note's or card's box: {kind, chunk, id, sentence}
  let draft = null; // the text typed in an open box in its row, while it is drawn again
  let resumeAfterNote = false;
  let showCaptures = null; // opens the panel on the Captures tab (contextPanel)
  let captureQueue = Promise.resolve(); // the changes the keys and the buttons asked for
  let fresh = new Set(); // ids of captures whose flag slides out on the next draw
  let tones = null; // the AudioContext, made on the first sound
  let ringing = 0; // the tones sounding now

  sortCaptures(); // on one sentence, in the dock's order
  const elementOf = (capture) => (capture.chunk === null ? "" : chunks[capture.chunk]?.[3] || "");
  const capturesOn = (id, kind) =>
    id ? captures.filter((c) => elementOf(c) === id && (!kind || c.type === kind)) : [];

  // reading order: found ones by their sentence and the dock's order, then those not read,
  // then those not found, then those put back while the document had no audiobook (#934)
  function sortCaptures() {
    const rank = { found: 0, "not-read": 1, "not-found": 2, "no-audiobook": 3 };
    captures = captures
      .map((capture, at) => [capture, at])
      .sort(
        ([a, i], [b, j]) =>
          rank[a.state] - rank[b.state] ||
          (a.state === "found" ? a.chunk - b.chunk || KINDS.indexOf(a.type) - KINDS.indexOf(b.type) : 0) ||
          i - j,
      )
      .map(([capture]) => capture);
  }

  // whether chunk `index` is a sentence of a skipped note the listener never hears: its text,
  // and its hint, whose sentence on the page is the note's first, unless the hint reads that
  // sentence too, as in an older audiobook (#2305)
  function unheard(index) {
    if (!skippingNotes || index < 0) return false;
    return skippable.some((each) => {
      if (each === chosenNote) return false;
      const from = each.note.shared ? each.from : (each.hint ?? each.from);
      return from <= index && index <= each.last;
    });
  }

  // the sentence a key acts on: the one being read, or the one that just ended while the
  // voice is in the first 1.2 s of the next, counted from the start of the next one's first
  // piece (#480); the chunk its element starts with. With Skip footnotes on, never a
  // sentence of a skipped note, which was not heard, but the last one read before it (#2462)
  function captureTarget() {
    if (current < 0) return null;
    let at = current;
    // a step still waiting for the seek before it is where the voice is: the audio's time
    // is that older seek's (#2505)
    const time = pending ? pending.time : bookTime();
    const early = !audio.paused && time - chunks[firstOf[current]][0] < CAPTURE_BACK;
    if (early || unheard(current)) {
      const id = chunks[current][3];
      let back = current - 1;
      while (back >= 0 && (!chunks[back][3] || chunks[back][3] === id || unheard(back))) back--;
      if (back >= 0) at = back;
    }
    const id = chunks[at][3];
    const element = id ? document.getElementById(id) : null;
    return element ? { id, chunk: Number(element.dataset.chunk), element } : null;
  }

  // the audio output is open only while a tone sounds: an open one keeps the computer awake
  function openTones() {
    tones = tones || new AudioContext();
    tones.resume().catch(() => {});
  }

  function restTones() {
    if (!ringing) tones.suspend().catch(() => {});
  }

  // a press that starts the voice opens the output once for the soft sound (#2341), which comes
  // later, with no press: WebKit leaves an output first opened then silent
  function readyTones() {
    if (!sounding || listen.dataset.silentCue !== "sound") return;
    try {
      openTones();
      restTones();
    } catch {
      // no audio here
    }
  }

  // a short tone of the kind's own pitch, if Settings leaves the sounds on; made in this
  // page, never fetched. The one for an item skipped silently is softer than a capture's.
  function sound(kind) {
    if (!sounding) return;
    const [peak, rise, fall] = kind === "silent" ? [0.04, 0.04, 0.25] : [0.08, 0.01, 0.18];
    try {
      openTones();
      const now = tones.currentTime;
      const tone = tones.createOscillator();
      const gain = tones.createGain();
      tone.type = "sine";
      tone.frequency.value = TONES[kind];
      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.exponentialRampToValueAtTime(peak, now + rise);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + fall);
      tone.connect(gain).connect(tones.destination);
      tone.onended = () => {
        ringing--;
        restTones();
      };
      tone.start(now);
      tone.stop(now + fall + 0.02);
      ringing++;
    } catch {
      // no audio here: a capture's toast says it
    }
  }

  // `boxed`: the text of the box open now is being saved
  async function captureCall(url, method, body, boxed = false) {
    try {
      const options = { method };
      if (body) {
        options.headers = { "content-type": "application/json" };
        options.body = JSON.stringify(body);
      }
      return await send(url, options);
    } catch (error) {
      hideToast();
      const area = boxed ? openBox() : null;
      if (area) refusedIn(area, explain(error));
      else say(explain(error), true);
      return null;
    }
  }

  // a refused save from a note's or card's box says why beside the box, and in the status
  // line without taking the focus there: over the figures pane the panel closes when the
  // focus leaves it (#2302), and the text the message says is still in the box would be out
  // of sight (#2466)
  function refusedIn(area, said) {
    const box = area.closest(".cp-edit");
    let why = box.querySelector(".cp-refused");
    if (!why) {
      why = made("p", "note cp-refused");
      why.id = `${area.id}-refused`;
      area.setAttribute("aria-describedby", `${area.getAttribute("aria-describedby")} ${why.id}`);
      box.querySelector(".buttons").before(why);
    }
    sayIn(why, said);
    say(said);
    showCaptures?.();
    area.focus();
    why.scrollIntoView({ block: "nearest" });
  }

  function flagOf(kind) {
    const flag = document.createElement("span");
    flag.className = `flag f-${kind}`;
    flag.setAttribute("aria-hidden", "true");
    flag.append(captureButtons[kind].querySelector("svg").cloneNode(true));
    return flag;
  }

  function tell(said, kind = null, then = null) {
    clearTimeout(toastTimer);
    toastSaid.textContent = said;
    toastFlag.hidden = !kind;
    toastFlag.className = kind ? `flag f-${kind}` : "flag";
    toastFlag.replaceChildren(...(kind ? [captureButtons[kind].querySelector("svg").cloneNode(true)] : []));
    undo = then;
    undoButton.hidden = !then;
    toast.hidden = false;
    say(said); // the status line, for screen readers
    toastTimer = setTimeout(hideToast, TOAST_FOR);
  }

  function hideToast() {
    clearTimeout(toastTimer);
    const inside = toast.contains(document.activeElement);
    toast.hidden = true;
    toastSaid.textContent = ""; // a hidden toast says nothing a later check could read
    undo = null;
    if (inside) play.focus(); // the button pressed goes away: the focus goes to the player
  }

  // the Undo waits its turn behind the changes asked for before it, so it never undoes a
  // change whose answer has not come back yet
  undoButton.addEventListener("click", () => {
    const then = undo;
    hideToast();
    if (then) captureQueue = captureQueue.then(then);
  });

  // `place` names the sentence: {chunk} of the one read, or {item} of a pane item (#2470)
  async function addCapture(kind, place, text = "", boxed = false) {
    const body = { type: kind, ...place, audiobook: data.audiobook, text };
    const capture = await captureCall(capturesUrl, "POST", body, boxed);
    if (!capture) return null;
    fresh.add(capture.id);
    keepCapture(capture);
    sound(kind);
    tell(savedWords(kind, capture.page), kind, () => removeCapture(capture));
    return capture;
  }

  // a PDF's page where the sentence starts, as the saved files name it (#888); other
  // documents have no pages, so their toast names none
  function savedWords(kind, page) {
    return page ? tr(`capture.saved_${kind}_page`, { page }) : tr(`capture.saved_${kind}`);
  }

  async function removeCapture(capture) {
    // only the toast's Undo of "Note saved." reaches a note (or card) whose box is open (#921): text
    // typed there is never dropped without asking, so the Undo goes back to the box
    const open = editing === capture.id ? openBox() : null;
    if (open && open.value !== (captures.find((c) => c.id === capture.id)?.text ?? capture.text)) {
      toOpenBox();
      return;
    }
    // text typed while the removal is on its way would go with the box when the answer
    // closes it, so the box takes none until then and says why (#955)
    removing = capture.id;
    if (open) holdBox(open, true);
    const gone = await captureCall(`${capturesUrl}/${capture.id}`, "DELETE");
    removing = null;
    if (!gone) {
      const still = editing === capture.id ? openBox() : null;
      if (still) holdBox(still, false);
      return;
    }
    if (editing === gone.id) {
      editing = null;
      draft = null;
      resumeVoice(); // its box closes with it, as Cancel would close it
    }
    captures = captures.filter((c) => c.id !== gone.id);
    drawCaptures();
    tell(tr(`capture.removed_${gone.type}`), gone.type, () => restoreCapture(gone.id));
  }

  async function restoreCapture(id) {
    const capture = await captureCall(`${capturesUrl}/${id}/restore`, "POST");
    if (!capture) return;
    fresh.add(capture.id);
    keepCapture(capture);
    tell(tr("capture.restored"), capture.type);
  }

  function keepCapture(capture) {
    const { id, type, sentence, text: words, chunk, state } = capture;
    captures = [...captures.filter((c) => c.id !== id), { id, type, sentence, text: words, chunk, state }];
    sortCaptures();
    drawCaptures();
  }

  // what a key or a menu captures at: the sentence a key acts on, or pane item `item` (#2470),
  // each with where the server is to place it, the captures of its kind there, the
  // sentence a box quotes, and where the focus goes back to after a box (null: the dock's
  // key). A key on an item's notice or on its caption's bare label captures that item, so a
  // figure has one quote whichever control took it (#2471); null also for an item without
  // any text, once the page has said so.
  function targetOf(item) {
    if (item !== null) return itemTarget(item);
    const target = captureTarget(); // the sentence when the key was pressed
    if (!target) return null;
    const block = itemReadAt(target.id);
    if (block !== null) {
      const named = itemTarget(block);
      if (!named) tell(tr("capture.no_text"));
      return named && { ...named, back: () => null };
    }
    return {
      place: { chunk: target.chunk },
      captures: (kind) => capturesOn(target.id, kind),
      sentence: () => printedOf(target.element),
      back: () => null,
    };
  }

  // Q and M, or Quote and Mark of a pane item's menu: one change at a time, in the order
  // pressed; a second press on the same sentence removes what the first one set
  function toggleCapture(kind, item = null) {
    if (capturesOff) {
      say(tr(offSaid[capturesOff] ?? "error.captures-unreadable"), true);
      return;
    }
    const target = targetOf(item);
    if (!target) return;
    hideToast(); // the toast's Undo was for the change before this one
    captureQueue = captureQueue.then(() => {
      const there = target.captures(kind)[0];
      return there ? removeCapture(there) : addCapture(kind, target.place);
    });
  }

  // the box open now, if one is: a new note's or card's, or one in its row
  function openBox() {
    if (composing) return composerBox.querySelector("textarea");
    if (editing !== null) return rowOf(editing)?.querySelector("textarea") || null;
    return null;
  }

  // a draft is never thrown away without asking: while a box is open, N and C, the Note and
  // Card keys and another capture's Edit go back to it
  function toOpenBox() {
    const box = openBox();
    if (!box) return false;
    showCaptures?.();
    box.focus();
    say(CAPTURE_BOX_WORDS[box.dataset.kind]().open);
    return true;
  }

  // N and C, or Note and Card of a pane item's menu: the voice pauses and the box opens, on
  // the sentence's note or card if it has one
  function startBox(kind, item = null) {
    if (capturesOff) {
      say(tr(offSaid[capturesOff] ?? "error.captures-unreadable"), true);
      return;
    }
    if (toOpenBox()) return;
    const target = targetOf(item);
    if (!target) return;
    captureQueue = captureQueue.then(() => {
      if (toOpenBox()) return;
      const there = target.captures(kind)[0];
      if (there) {
        openNote(there.id);
        return;
      }
      pauseForNote();
      editing = null;
      composing = { kind, place: target.place, sentence: target.sentence(), back: target.back };
      drawComposer();
      showCaptures?.();
      composerBox.querySelector("textarea")?.focus();
    });
  }

  // the sentence as printed, which a card's front is (D-57): without the words the sheet
  // adds for screen readers, such as "(not read)" after a cut, its "Not read:" tag, a
  // notice box's "Shown beside" button (#2300) or its drawn formula (#2474)
  function printedOf(element) {
    const copy = element.cloneNode(true);
    const added = ".visually-hidden, .unread-tag, .shown-beside, .math-box";
    copy.querySelectorAll(added).forEach((each) => each.remove());
    return copy.textContent.trim();
  }

  for (const kind of KINDS) {
    captureButtons[kind].addEventListener("click", () => (BOXED.includes(kind) ? startBox(kind) : toggleCapture(kind)));
  }

  // the keys are pressed while the sentence being read, or the item it stands for, has a
  // quote or a mark
  function captureState() {
    const id = current >= 0 ? chunks[current][3] : "";
    for (const kind of KINDS) {
      const button = captureButtons[kind];
      button.disabled = Boolean(capturesOff) || !id;
      if (!BOXED.includes(kind)) button.setAttribute("aria-pressed", String(capturesReadAt(id, kind).length > 0));
    }
  }

  // ---- capturing a figures pane item (#2470, #2342) ----------------------------------------
  // An item the audiobook reads some text of has a Capture button beside its Enlarge button.
  // Its menu, drawn once and moved into the item it opens from (a paper may hold 96 items),
  // captures the item as Note, Quote, Card or Mark at the sentence the page's data names for
  // it (`items`): its caption's first sentence with its label, else its own; the server works
  // the same sentence out from the item's block. The capture is an ordinary one. An item's
  // captures are those shown at that sentence, at the sentence its anchor opens with (a
  // caption's bare "Fig. 2."), or at its own notice box, where a key put one before #2471: its
  // flags, its menu's checks and the toggles all ask `itemCaptures`.
  const itemRows = new Map(); // block -> {chunk, opens, text}
  const itemMenuList = document.getElementById("item-capture-menu");
  const ITEM_LETTERS = { n: "note", q: "quote", c: "card", m: "mark" };

  // rows of a chapter that arrives replace those the page has: a caption read a chapter
  // after its item then takes over, as it does on the server
  function takeItemRows(rows) {
    for (const [block, chunk, opens, words] of rows || []) itemRows.set(block, { chunk, opens, text: words });
  }
  takeItemRows(data.items);

  function itemCaptures(block, kind = null) {
    const row = itemRows.get(block);
    const ids = new Set([`b${block}`]);
    for (const chunk of row ? [row.chunk, row.opens] : []) {
      if (chunks[chunk]?.[3]) ids.add(chunks[chunk][3]);
    }
    return captures.filter((c) => ids.has(elementOf(c)) && (!kind || c.type === kind));
  }

  // the block of the item that sentence `id` stands for (#2471): a notice box's item, or the
  // one whose caption opens with it as its bare label ("Fig. 2."); null for every other
  // sentence. A notice is the app's own words and a bare label says nothing, so a key there
  // means the item.
  function itemReadAt(id) {
    if (!id) return null;
    if (document.getElementById(id)?.classList.contains("notice")) return Number(id.slice(1)); // "b12"
    for (const [block, row] of itemRows) {
      if (row.opens !== row.chunk && chunks[row.opens]?.[3] === id) return block;
    }
    return null;
  }

  function capturesReadAt(id, kind = null) {
    const block = itemReadAt(id);
    return block === null ? capturesOn(id, kind) : itemCaptures(block, kind);
  }

  // its Capture button, while the pane shows it: where the focus goes back to after a box
  function shownCaptureButton(block) {
    const item = paneItems.get(block);
    const button = item?.querySelector(".pane-capture");
    if (!button || item.hidden || focusing || figuresFold?.minimised()) return null;
    return button.getClientRects().length ? button : null;
  }

  function itemTarget(block) {
    const row = itemRows.get(block);
    if (!row) return null;
    return {
      place: { item: block },
      captures: (kind) => itemCaptures(block, kind),
      sentence: () => row.text,
      back: () => shownCaptureButton(block),
    };
  }

  // the entries as the item's captures stand: a check on a Quote or Mark it has, and where it
  // has a note or a card, "Edit note" or "Edit card" in place of the kind
  function drawItemMenu() {
    const block = Number(itemMenu?.button()?.dataset.block);
    for (const entry of itemMenuList.querySelectorAll("[data-kind]")) {
      const kind = entry.dataset.kind;
      const held = itemCaptures(block, kind).length > 0;
      if (BOXED.includes(kind)) {
        const label = entry.querySelector(".view-label");
        label.textContent = held ? label.dataset.edit : label.dataset.new;
      } else entry.setAttribute("aria-checked", String(held));
    }
  }

  // the whole open menu in the pane list's view: the last item's opens below its end, and
  // an item that arrives on top pushes it down; ceil so integer scrollTop (WebKit) does not
  // truncate a fractional overflow and leave the foot clipped
  function itemMenuInView() {
    if (!itemMenu?.open()) return;
    const list = paneList.getBoundingClientRect();
    const box = itemMenuList.getBoundingClientRect();
    if (box.bottom > list.bottom) paneList.scrollTop += Math.ceil(box.bottom - list.bottom);
    else if (box.top < list.top) paneList.scrollTop -= Math.ceil(list.top - box.top);
  }

  const itemMenu =
    itemMenuList && paneList
      ? menuButton(itemMenuList, {
          opened: (button) => {
            button.after(itemMenuList);
            drawItemMenu();
            itemMenuList.hidden = false;
            itemMenuInView();
          },
          inside: (target) => itemMenuList.contains(target) || Boolean(itemMenu?.button()?.contains(target)),
          // the menu closed and the focus on the Capture button: Quote and Mark never touch
          // the audio; Note and Card pause it and open the box, as N and C do
          choose: (entry, button) => {
            const block = Number(button.dataset.block);
            if (BOXED.includes(entry.dataset.kind)) startBox(entry.dataset.kind, block);
            else toggleCapture(entry.dataset.kind, block);
          },
        })
      : null;
  if (itemMenu) {
    // N, Q, C and M choose the entries for this item, never for the sentence being read;
    // with the keys switched off they do nothing, as everywhere
    itemMenuList.addEventListener("keydown", (event) => {
      if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
      const kind = ITEM_LETTERS[event.key.toLowerCase()];
      if (!kind || !shortcutsOn()) return;
      event.preventDefault();
      if (!event.repeat) itemMenuList.querySelector(`[data-kind="${kind}"]`)?.click();
    });
  }

  // the item's open menu closes when it leaves the pane (the focus then goes to the list) or
  // the pane is minimised
  function keepItemMenu() {
    if (!itemMenu?.open()) return;
    const item = itemMenu.button()?.closest(".pane-item");
    if (item && !item.hidden && !figuresFold?.minimised()) {
      itemMenuInView();
      return;
    }
    const held = itemMenuList.contains(document.activeElement);
    itemMenu.shut();
    if (held && !figuresFold?.minimised()) paneList.focus({ preventScroll: true });
  }

  // under each item's name, a flag per kind captured at it, in the dock's order: inside its
  // button, under the name and over its picture, hidden from screen readers, with the words
  // after the Capture button; none drawn without a capture
  function drawItemFlags() {
    if (!paneList) return;
    for (const [block, item] of paneItems) {
      const button = item.querySelector(".pane-capture");
      const kinds = button ? KINDS.filter((kind) => itemCaptures(block, kind).length) : [];
      let strip = item.querySelector(".pane-flags");
      let held = item.querySelector(".pane-held");
      if (!kinds.length) {
        strip?.remove();
        held?.remove();
        continue;
      }
      if (!strip) {
        strip = made("span", "pane-flags flagstrip");
        strip.setAttribute("aria-hidden", "true");
        item.querySelector(".pane-play > span")?.after(strip);
        held = made("p", "visually-hidden pane-held");
        button.after(held);
      }
      strip.replaceChildren(...kinds.map(flagOf));
      const kindWords = kinds.map((kind) => tr(`capture.${kind}`)).join(", ");
      held.textContent = tr("capture.item_held", { kinds: kindWords });
    }
    if (itemMenu?.open()) drawItemMenu();
  }

  // ---- the flags and the ticks ----

  // the kinds on each sentence, in the dock's order
  function kindsBySentence() {
    const found = new Map();
    for (const capture of captures) {
      const id = elementOf(capture);
      if (!id) continue;
      if (!found.has(id)) found.set(id, new Map());
      found.get(id).set(capture.type, capture.id);
    }
    return found;
  }

  // where the flags must end: the left edge of the figures pane (#2297) or the panel,
  // whichever beside the desk is nearer; over the page (the panel below 1700 px, #2302) or
  // hidden neither takes room from them
  function flagRoom() {
    let room = Infinity;
    for (const id of ["figures", "context"]) {
      const area = document.getElementById(id);
      if (!area || getComputedStyle(area).position !== "sticky") continue;
      const at = area.getBoundingClientRect();
      if (at.width) room = Math.min(room, at.left);
    }
    return room;
  }

  function placeFlags() {
    const box = sheet.getBoundingClientRect();
    const column = text.getBoundingClientRect();
    const wanted = [];
    if (!focusing) {
      for (const [id, kinds] of kindsBySentence()) {
        for (const kind of KINDS) if (kinds.has(kind)) wanted.push({ id, kind, capture: kinds.get(kind) });
      }
    }
    const old = new Map([...flags.children].map((flag) => [`${flag.dataset.for} ${flag.dataset.kind}`, flag]));
    const lines = new Map();
    const drawn = wanted.map(({ id, kind, capture }) => {
      let flag = old.get(`${id} ${kind}`);
      old.delete(`${id} ${kind}`);
      if (!flag) {
        flag = flagOf(kind);
        flag.dataset.for = id;
        flag.dataset.kind = kind;
        if (fresh.has(capture)) flag.classList.add("new"); // slides out of the sheet's edge
      }
      if (!lines.has(id)) lines.set(id, { lines: linesOf(document.getElementById(id)), n: 0 });
      const at = lines.get(id);
      flag.hidden = !at.lines.length;
      flag.dataset.n = String(at.n++);
      return flag;
    });
    for (const flag of old.values()) flag.remove();
    flags.replaceChildren(...drawn);
    const room = flagRoom() - column.right - 8; // to the panel beside the desk, if one is
    for (const flag of drawn) {
      if (flag.hidden) continue;
      const at = lines.get(flag.dataset.for);
      const first = at.lines[0];
      const height = flag.offsetHeight;
      const width = flag.offsetWidth;
      // side by side, in the dock's order; four on one sentence may not fit before the panel,
      // so they overlap like stacked index tabs, each later one over the free edge of the one
      // before, its icon still clear (#1691)
      const squeezed = at.n > 1 ? (room - width) / (at.n - 1) : Infinity;
      const step = Math.max(Math.min(width + 2, squeezed), width / 2);
      flag.style.top = `${first.top - box.top - sheet.clientTop + (first.height - height) / 2}px`;
      flag.style.left = `${column.right - box.left - sheet.clientLeft + 8 + Number(flag.dataset.n) * step}px`;
    }
    if (fresh.size) {
      fresh = new Set();
      requestAnimationFrame(() =>
        requestAnimationFrame(() => flags.querySelectorAll(".flag.new").forEach((f) => f.classList.remove("new"))),
      );
    }
    // in Focus: right of the stage's sentence, at its first line
    const kinds = new Set(focusing && marked ? capturesReadAt(marked.id).map((capture) => capture.type) : []);
    const staged = kinds.size ? linesOf(focusNow) : [];
    focusFlags.hidden = !staged.length;
    focusFlags.replaceChildren(...(staged.length ? KINDS.filter((k) => kinds.has(k)).map(flagOf) : []));
    if (staged.length) {
      const at = focusFlags.parentElement.getBoundingClientRect();
      const right = Math.max(...staged.map((r) => r.right));
      focusFlags.style.top = `${staged[0].top - at.top + (staged[0].height - focusFlags.offsetHeight) / 2}px`;
      focusFlags.style.left = `${right - at.left + 8}px`;
    }
  }

  function drawTicks() {
    const length = Number(timeline.max) || 0;
    const seen = new Set();
    const ticks = [];
    for (const kind of KINDS) {
      for (const capture of captures) {
        if (capture.type !== kind || capture.chunk === null) continue;
        const time = chunks[firstOf[capture.chunk]][0];
        if (seen.has(`${kind} ${time}`)) continue;
        seen.add(`${kind} ${time}`);
        const tick = document.createElementNS(captureTicks.namespaceURI, "rect");
        tick.setAttribute("class", `f-${kind}`);
        tick.setAttribute("x", `${length > 0 ? (time / length) * 100 : 0}%`);
        tick.setAttribute("y", "0");
        tick.setAttribute("width", "7");
        tick.setAttribute("height", "10");
        ticks.push(tick);
      }
    }
    captureTicks.replaceChildren(...ticks);
  }

  // ---- the panel's list and the note box ----

  function made(tag, className, words) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (words !== undefined) element.textContent = words;
    return element;
  }

  function action(words, then) {
    const button = made("button", "sm quiet", words);
    button.type = "button";
    button.addEventListener("click", then);
    return button;
  }

  // the open box of a note or card being removed: read-only, its live line saying so
  function holdBox(area, on) {
    holdCaptureBox(area, on, CAPTURE_BOX_WORDS[area.dataset.kind]().removing);
  }

  // an icon of the page's sprite, small, as templates/_icons.html draws it
  function spriteIcon(name) {
    const svg = document.createElementNS(captureTicks.namespaceURI, "svg");
    svg.setAttribute("class", "i s");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("focusable", "false");
    const use = document.createElementNS(captureTicks.namespaceURI, "use");
    use.setAttribute("href", `#i-${name}`);
    svg.append(use);
    return svg;
  }

  function quoted(sentence) {
    const quote = made("blockquote", "cp-text", sentence);
    quote.lang = text.lang;
    return quote;
  }

  function row(capture) {
    const item = made("li", "capture-row");
    item.dataset.kind = capture.type;
    item.dataset.capture = capture.id;
    item.append(flagOf(capture.type), made("p", "cp-kind", tr(`capture.kind_${capture.type}`)));
    if (capture.state === "found") {
      const [time, , chapter] = chunks[firstOf[capture.chunk]]; // the sentence's start (#480)
      item.append(made("p", "cp-at", tr("capture.at", { n: chapter + 1, time: clockOf(time) })));
    } else {
      const words = {
        "not-read": tr("capture.not_read"),
        "not-found": tr("capture.not_found"),
        "no-audiobook": tr("capture.no_audiobook"),
      };
      const notice = made("p", "cp-state", words[capture.state]);
      // a state the page can't act on: an icon beside its word, every one (#955)
      notice.prepend(spriteIcon("info"));
      item.append(notice);
    }
    const quote = quoted(capture.sentence);
    item.append(quote);
    if (capture.sentence.length > 200) {
      quote.classList.add("clamped");
      const more = action(tr("capture.show_all"), () => {
        const open = quote.classList.toggle("clamped") === false;
        more.textContent = open ? tr("capture.show_less") : tr("capture.show_all");
        more.setAttribute("aria-expanded", String(open));
      });
      more.classList.add("cp-more");
      more.setAttribute("aria-expanded", "false");
      item.append(more);
    }
    if (editing === capture.id) {
      const value = draft ?? capture.text;
      const box = noteBox(capture.type, value, capture.id, (words) => saveNote(capture, words), () => closeNote(capture.id));
      if (removing === capture.id) holdBox(box.querySelector("textarea"), true);
      item.append(box);
      return item;
    }
    if (capture.text) item.append(made("p", "cp-note", capture.text));
    const actions = made("p", "cp-actions");
    if (capture.state === "found") {
      actions.append(action(tr("capture.go_to"), () => playFrom(firstOf[capture.chunk], isPlaying())));
    }
    if (BOXED.includes(capture.type)) {
      const edit = action(CAPTURE_BOX_WORDS[capture.type]().edit, () => openNote(capture.id));
      edit.classList.add("cp-edit-box");
      actions.append(edit);
    }
    actions.append(action(tr("capture.remove"), () => (captureQueue = captureQueue.then(() => removeCapture(capture)))));
    item.append(actions);
    return item;
  }

  // a note's box, or the box of a card's back, as on the Captures page (app.js), with the
  // voice's pause said above it
  function noteBox(kind, value, key, save, cancel) {
    const paused = made("p", "cp-paused", tr("capture.paused"));
    return captureBox(kind, value, key, { save, cancel, saving: tr("capture.save"), before: [paused] });
  }

  function drawComposer() {
    if (!composing) {
      if (composerBox.contains(document.activeElement)) capturesTab.focus({ preventScroll: true });
      composerBox.replaceChildren();
      composerBox.className = "";
      capturesEmpty.hidden = captures.length > 0;
      return;
    }
    capturesEmpty.hidden = true;
    composerBox.className = "capture-composer";
    const kind = composing.kind;
    composerBox.replaceChildren(
      flagOf(kind),
      made("p", "cp-kind", tr(`capture.kind_${kind}`)),
      quoted(composing.sentence), // a card's front: shown, never a field
      noteBox(kind, "", "new", saveNewNote, () => closeComposer(true)),
    );
  }

  function rowOf(id) {
    return captureList.querySelector(`li[data-capture="${CSS.escape(id)}"]`);
  }

  // the voice pauses while a note's or card's box is open and goes on after it closes (#397)
  function pauseForNote() {
    if (focusing) setFocus(false);
    if (editing === null && composing === null) resumeAfterNote = isPlaying();
    pauseAudio();
  }

  function resumeVoice() {
    if (resumeAfterNote) {
      holdPause = false;
      audio.play().catch(() => {});
    }
    resumeAfterNote = false;
  }

  function openNote(id) {
    if (!captures.some((c) => c.id === id && BOXED.includes(c.type))) return;
    if (toOpenBox()) return;
    pauseForNote();
    composing = null;
    drawComposer();
    draft = null;
    editing = id;
    drawList();
    showCaptures?.();
    rowOf(id)?.querySelector("textarea")?.focus();
  }

  function closeNote(id) {
    editing = null;
    draft = null;
    drawList();
    rowOf(id)?.querySelector(".cp-edit-box")?.focus();
    resumeVoice();
  }

  // `back`: the box was cancelled or saved empty, and the focus goes back to what opened it
  // (a pane item's Capture button while the pane shows it, #2470), else to the dock's key
  function closeComposer(back) {
    const kind = composing?.kind ?? "note";
    const opener = back ? composing?.back() : null;
    composing = null;
    drawComposer();
    if (back) (opener || captureButtons[kind]).focus();
    resumeVoice();
  }

  async function saveNewNote(value) {
    const note = composing;
    if (!note || note.saving) return; // a double click or a second Ctrl+Enter sends one (#921)
    if (!value.trim()) {
      closeComposer(true); // nothing written, nothing kept
      return;
    }
    note.saving = true;
    const capture = await addCapture(note.kind, note.place, value, true);
    note.saving = false;
    if (!capture) return;
    closeComposer(false);
    rowOf(capture.id)?.querySelector(".cp-edit-box")?.focus();
  }

  async function saveNote(capture, value) {
    if (removing === capture.id) return; // its removal is on its way: the box says so
    if (!value.trim()) {
      editing = null; // a note or card emptied is removed, with Undo
      draft = null;
      await removeCapture(capture);
      captureButtons[capture.type].focus();
      resumeVoice();
      return;
    }
    const saved = await captureCall(`${capturesUrl}/${capture.id}`, "PATCH", { text: value }, true);
    if (!saved) return;
    editing = null;
    draft = null;
    keepCapture(saved);
    sound(saved.type);
    tell(savedWords(saved.type, saved.page), saved.type);
    closeNote(capture.id);
  }

  function drawList() {
    // the focus never falls out of the panel while its rows are drawn again: over the page
    // that would close it (#444); the caller puts it where it belongs
    const open = editing === null ? null : rowOf(editing)?.querySelector("textarea");
    const typing = open && document.activeElement === open;
    if (open) draft = open.value; // what is typed is kept while the rows are drawn again
    if (captureList.contains(document.activeElement)) capturesTab.focus({ preventScroll: true });
    captureList.replaceChildren(...captures.map(row));
    if (typing) rowOf(editing)?.querySelector("textarea")?.focus();
    capturesEmpty.hidden = captures.length > 0 || composing !== null;
    capturesTab.textContent = tr("capture.tab_count", { n: captures.length });
  }

  function drawCaptures() {
    drawList();
    drawTicks();
    captureState();
    drawItemFlags();
    placeBars();
    drawShelf();
  }

  // the shelf item's flag strip and the words its link's name says, as the server draws them
  // (templates/_icons.html, flagstrip); left as drawn while this page captures nothing
  function drawShelf() {
    if (!shelfItem || capturesOff) return;
    const strip = shelfItem.querySelector(".flagstrip");
    if (strip) {
      const said = strip.nextElementSibling;
      if (strip.nextSibling?.nodeType === Node.TEXT_NODE) strip.nextSibling.remove();
      if (said?.classList.contains("visually-hidden")) said.remove();
      strip.remove();
    }
    const counted = KINDS.map((kind) => [kind, captures.filter((c) => c.type === kind).length]).filter(([, n]) => n);
    if (!counted.length) return;
    const flagstrip = made("span", "flagstrip");
    flagstrip.setAttribute("aria-hidden", "true");
    for (const [kind, n] of counted) {
      const flag = made("span", `flag f-${kind}`);
      flag.append(spriteIcon(kind));
      const each = made("span", "fs");
      each.append(flag, made("span", "num", String(n)));
      flagstrip.append(each);
    }
    const words = counted.map(([kind, n]) => tr(`library.${kind}s`, { n })).join(", ");
    shelfItem.append(flagstrip, " ", made("span", "visually-hidden", words));
  }

  // the sheet's View menu and the one of Focus (#2320, #2323), each as what shuts it: the one
  // whose button setFocus() hides, so it is not open when its button comes back
  const viewMenus = [];
  if (itemMenu) viewMenus.push(itemMenu.shut); // and a pane item's: Focus shows no pane (#2470)

  function setFocus(on) {
    if (on === focusing) return;
    focusing = on;
    for (const shut of viewMenus) shut();
    document.documentElement.classList.toggle("focus-listening", on);
    focusView.hidden = !on;
    stage();
    placeBars(); // leaving Focus: back on the sheet
    pad();
    // Focus shows the reading itself, and leaving it comes back to the reading: either way
    // the page follows the reading again, and Back to the reading has nothing to offer
    followAgain();
    if (on) {
      focusView.focus(); // a panel open over the page closes, as the focus leaves it (#447)
      return;
    }
    reveal(marked);
    focusOn.focus();
  }
  focusOn.addEventListener("click", () => setFocus(true));
  focusOff.addEventListener("click", () => setFocus(false));
  // Focus has a View button of its own (#2323, spec #2294 decision 21). Wired before the keys
  // below, so that Esc reaches its open menu first and leaves Focus only when pressed again.
  viewMenus.push(
    viewMenu("focus-view", {
      figures: () => foldByKey(figuresFold, "figures"),
      footnotes: () => foldByKey(stripFold, "footnotes"),
      leave: () => setFocus(false),
    }),
  );

  // ---- the keys (#394) ------------------------------------------------------------------
  // Space, the arrows and Shift with them on a focused control do what the control does; no
  // key acts while the person types, while a dialog is open, or with ⌘, Ctrl or Alt held,
  // so no browser or system shortcut is taken.
  const CONTROLS = "button, a[href], input, select, textarea, summary, audio, [role='tab'], [tabindex]:not([tabindex='-1'])";

  // A control of the figures pane or the footnote strip that a pointer focused, or the list
  // WebKit focuses instead of a clicked button there, leaves Space and the arrows to the
  // player, as P is left (#461): a listener clicks there while the voice reads, and nothing on
  // the screen would say why the keys most used had stopped working (#2462). One the keyboard
  // reached keeps them (#394), so a list reached so still scrolls by them.
  const ASIDE = "#figures, #footnotes";
  let pointing = false; // a pointer is pressed
  let clicked = null; // the element a pointer focused, while it keeps the focus
  document.addEventListener(
    "pointerdown",
    (event) => {
      pointing = true;
      // a press inside what has the focus already moves none
      const held = document.activeElement;
      if (held && held !== document.body && held.contains(event.target)) clicked = held;
    },
    true,
  );
  for (const name of ["pointerup", "pointercancel"]) {
    document.addEventListener(name, () => (pointing = false), true);
  }
  document.addEventListener("focusin", (event) => (clicked = pointing ? event.target : null));
  // whether `target`, a control, leaves Space and the arrows to the player; a drawn formula's
  // box keeps the arrows, which scroll it (#2474)
  const leftToPlayer = (target) =>
    target === clicked && Boolean(target.closest(ASIDE)) && !target.matches(".math-box");

  // − and + step the speed by 0.05, as the panel's buttons (#651), and say it
  function stepSpeed(by) {
    if (!playerSpeed.set(playerSpeed.value + by * 0.05, true)) return; // at a limit
    say(tr("player.speed_now", { speed: speedSaid(playerSpeed.value) }));
  }

  // G folds the figures pane or brings it back, B the footnote strip, as their buttons do
  // and kept as theirs (#2319, spec #2294 decision 20). Focus listening shows neither
  // (decision 24): there the key changes what the page shows after it, and the status line
  // says so, as nothing on the screen does.
  function foldByKey(fold, area) {
    if (!fold) return;
    fold.toggle();
    if (!focusing) return;
    const minimised = fold.minimised();
    if (area === "figures") {
      say(minimised ? tr("player.figures_minimised_after") : tr("player.figures_shown_after"));
    } else {
      say(minimised ? tr("player.footnotes_minimised_after") : tr("player.footnotes_shown_after"));
    }
  }

  document.addEventListener("keydown", (event) => {
    if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
    if (document.querySelector("dialog[open]")) return;
    const key = event.key;
    // Esc leaves Focus from anywhere in it, a field or the speed list too, and with the keys
    // switched off (#394)
    if (key === "Escape") {
      if (!focusing) return;
      event.preventDefault();
      setFocus(false);
      return;
    }
    if (!shortcutsOn() || typing(event.target)) return;
    const onControl =
      event.target instanceof Element && event.target.closest(CONTROLS) && !leftToPlayer(event.target);
    const once = !event.repeat; // a held key toggles once (#394)
    if (key === " " && !onControl) {
      if (once) play.click();
    } else if ((key === "ArrowLeft" || key === "ArrowRight") && !onControl) {
      const by = key === "ArrowRight" ? 1 : -1;
      if (event.shiftKey) toChapter(chapterOfCurrent() + by, isPlaying());
      else document.getElementById(by > 0 ? "next-sentence" : "previous-sentence").click();
    } else if (key === "-") stepSpeed(-1);
    else if (key === "+" || key === "=") stepSpeed(1);
    else if (key === "f" || key === "F") {
      if (once) setFocus(!focusing);
    } else if (key === "s" || key === "S") {
      if (once) setSkipping(!skippingNotes); // also in Focus, which has no strip (#2307)
    } else if ((key === "p" || key === "P") && !focusing) {
      if (once) panelByKey?.(); // the focus stays where it is (#461)
    } else if (key === "g" || key === "G") {
      if (once) foldByKey(figuresFold, "figures");
    } else if (key === "b" || key === "B") {
      if (once) foldByKey(stripFold, "footnotes");
    } else if (key === "m" || key === "M") {
      if (once) toggleCapture("mark"); // also in Focus (#474, #397)
    } else if (key === "q" || key === "Q") {
      if (once) toggleCapture("quote"); // also in Focus (#397)
    } else if (key === "n" || key === "N") {
      if (once) startBox("note"); // leaves Focus: the box is in the panel (#397)
    } else if (key === "c" || key === "C") {
      if (once) startBox("card"); // as N (#1691)
    } else return;
    event.preventDefault();
  });

  // ---- following the reading (D-301) -----------------------------------------------------

  function followAgain() {
    following = true;
    back.hidden = true;
  }

  // the list a scroll from `target` moves instead of the page: the nearest box inside the page
  // that scrolls, has more than it shows and keeps a scroll to itself also at its end, as the
  // pane's and the strip's lists do (app.css). Any other box may hand a scroll on to the page.
  // The room left one way is not asked: the browser scrolls before a passive listener hears
  // of it.
  function scrollsInside(target) {
    for (let box = target instanceof Element ? target : null; box; box = box.parentElement) {
      if (box === document.body || box === document.documentElement) return null;
      const style = getComputedStyle(box);
      if (!/auto|scroll/.test(style.overflowY) || box.scrollHeight - box.clientHeight < 1) continue;
      return style.overscrollBehaviorY === "auto" ? null : box;
    }
    return null;
  }

  // only a scroll that moves the page stops the following: one of the figures pane's list or
  // the strip's leaves it on (#2457), and one of the strip's list leaves that list where the
  // listener put it
  function scrolledByHand(event) {
    const inside = scrollsInside(event.target);
    if (inside) {
      if (inside === stripList) stripScrolled = true;
      return;
    }
    if (focusing || !following) return;
    if (document.querySelector("dialog[open]")) return; // what scrolls is the dialog (#2303)
    if (!scrolls) {
      stopSettling(); // a jump still on its way gives way to the hand
      return;
    }
    following = false;
    back.hidden = false;
  }
  window.addEventListener("wheel", scrolledByHand, { passive: true });
  window.addEventListener("touchmove", scrolledByHand, { passive: true });
  document.addEventListener("keydown", (event) => {
    if (event.defaultPrevented || !SCROLL_KEYS.has(event.key)) return; // not a key taken above
    if (event.target.closest("button, input, select, textarea, audio, summary, a")) return;
    scrolledByHand(event);
  });
  back.addEventListener("click", () => {
    play.focus(); // the button hides itself: the focus goes to the player, not the page
    followAgain();
    reveal(marked);
  });

  // while the pointer is held down on the text, a passage is being selected: the page does not
  // move under it, and goes on with the next sentence after
  text.addEventListener("pointerdown", (event) => { selecting = event.button === 0; });
  for (const type of ["pointerup", "pointercancel", "blur"]) {
    window.addEventListener(type, () => { selecting = false; });
  }

  // ---- the audio element -----------------------------------------------------------------

  // the play button says what it does next: its name and its icon (DESIGN.md "Player dock")
  let saysPause = false; // what the play button says, which a press does
  function showPlaying(playing) {
    saysPause = playing;
    const name = playing ? tr("player.pause") : tr("player.play");
    play.setAttribute("aria-label", name);
    play.title = name;
    play.querySelector("use")?.setAttribute("href", playing ? "#i-pause" : "#i-play");
  }

  audio.addEventListener("play", () => {
    if (holdPause) {
      if (!audio.paused) audio.pause();
      showPlaying(false);
      return;
    }
    showPlaying(true);
    if (!frame) frame = requestAnimationFrame(tick);
    if (!stallWatch && !pending && loaded >= 0) watchSeekStall(audio.currentTime);
    if (stallWatch && !stallWatch.timer && !audio.seeking) armStallTimer();
  });
  audio.addEventListener("playing", () => {
    if (!stallWatch && !pending && loaded >= 0 && isPlaying()) watchSeekStall(audio.currentTime);
    if (stallWatch && !stallWatch.timer && !audio.seeking) armStallTimer();
  });
  audio.addEventListener("pause", () => {
    clearStallWatch();
    showPlaying(false);
    update();
    keepIfTouched();
  });
  // a seek from the system's media controls, or the replay of a file that ended, is a move too
  audio.addEventListener("seeking", () => {
    if (!ownSeek && loaded >= 0) passed = showsAt(bookTime());
    ownSeek = false;
  });
  audio.addEventListener("seeked", () => {
    if (holdPause && !audio.paused) audio.pause();
    if (stallWatch) armStallTimer();
    update();
  });
  audio.addEventListener("stalled", () => {
    // a voice that moved is judged by its timer: `stalled` also comes while it plays well
    if (stallWatch?.seeked && !stallWatch.moved && hasBufferedAhead(audio.currentTime)) nudgeStalledSeek();
  });
  audio.addEventListener("timeupdate", () => {
    checkStallProgress();
    if (audio.paused) update();
    // a hidden window draws no frames (#2307)
    else if (!returnFromNote() && !skipNote()) passItems(bookTime());
  });
  audio.addEventListener("ended", () => {
    clearStallWatch();
    if (returnFromNote()) return; // the file ended with the note played on its own (#2315)
    // the next chapter's file follows by itself (D-296); the M4B is one file
    if (data.mode === "mp3" && loaded >= 0 && loaded < chapters.length - 1) {
      seek(loaded + 1, chapters[loaded + 1].start, true, true);
    } else if (growing?.coming()) {
      growing.wait(); // the next chapter is still being made (#724)
      keepIfTouched();
    } else keepIfTouched(); // the end: nothing is offered for it next time
  });
  window.addEventListener("pagehide", keepIfTouched);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") keepIfTouched();
  });
  audio.addEventListener("error", () => {
    clearStallWatch();
    if (audio.getAttribute("src")) say(tr("player.load_failed"), true);
  });

  if (data.mode === "m4b") {
    // one file: the chapter follows the time
    audio.addEventListener("timeupdate", () => {
      const c = chapterAt(bookTime());
      if (c !== loaded) {
        loaded = c;
        showChapter(c);
      }
    });
  }
  growing = data.growing ? grow() : null;
  if (data.regenerating) watchRegenerating();
  seek(0, chapters[0].start, false);
  // under 1100 px the pane starts minimised, the text needing the room, and it follows the
  // window across that width until the listener folds or restores it: from then on their
  // choice stands (#2302, spec #2294 decision 23). A document with nothing for the pane was
  // drawn minimised and stays so until a choice (decision 8). The start state is no choice,
  // so it is never kept; a choice kept from another page wins over it, and the page was
  // drawn in that state already (#2317), until Reset layout drops it.
  const roomy = window.matchMedia("(min-width: 1100px)");
  const startsMinimised = () => data.empty.figures || !roomy.matches;
  function startState() {
    if (figuresFold && !figuresFold.chosen() && figuresFold.minimised() !== startsMinimised()) {
      figuresFold.set(startsMinimised(), false);
    }
  }
  startState();
  roomy.addEventListener?.("change", startState);
  const panel = contextPanel();
  termTips();
  panelByKey = panel?.byKey;
  showCaptures = panel?.show;
  // Reset layout (#2322, spec #2294 decisions 22 and 23): the page as it opens with no choice
  // made, at once: both areas in their default size and start state, which the pane follows
  // the window by again, and the side panel closed. Skip footnotes is no part of the layout.
  function resetLayout() {
    figuresSize?.reset();
    stripSize?.reset();
    figuresFold?.reset(startsMinimised());
    stripFold?.reset(data.empty.footnotes);
    panel?.close();
    layout.forget().then(
      () => say(tr("js.layout_reset")),
      (error) => say(explain(error), true),
    );
  }
  // the sheet's View menu (#2320): each item runs the code of its key, G, B, P or F; Reset
  // layout has none
  viewMenus.push(
    viewMenu("view", {
      figures: () => foldByKey(figuresFold, "figures"),
      footnotes: () => foldByKey(stripFold, "footnotes"),
      panel: () => panel?.byKey(),
      focus: () => setFocus(true),
      reset: resetLayout,
    }),
  );
  // the window's own View menu (#2324) is there in Focus listening and over a dialog too: an
  // item does what its key does there, so P nothing in Focus, and no key acts behind a dialog
  const unlessDialog = (act) => () => {
    if (!document.querySelector("dialog[open]")) act();
  };
  Object.assign(windowViews, {
    figures: unlessDialog(() => foldByKey(figuresFold, "figures")),
    footnotes: unlessDialog(() => foldByKey(stripFold, "footnotes")),
    panel: unlessDialog(() => {
      if (!focusing) panel?.byKey();
    }),
    focus: unlessDialog(() => setFocus(!focusing)),
    reset: resetLayout,
  });
  drawCaptures();

  // drawn disabled: a press before this script ran would be lost (#350, #427)
  for (const control of [
    play,
    timeline,
    document.getElementById("previous-sentence"),
    document.getElementById("next-sentence"),
    focusOn,
    focusOff,
    ...(skipSwitch ? [skipSwitch] : []),
    ...chapterButtons,
    ...(paneList ? paneList.querySelectorAll(".pane-play") : []),
    ...(paneList && canEnlarge ? paneList.querySelectorAll(".pane-enlarge") : []),
    // a pane item's Capture button and its menu, unless this page captures nothing (#2470)
    ...(paneList && !capturesOff ? paneList.querySelectorAll(".pane-capture") : []),
    ...(itemMenuList ? itemMenuList.querySelectorAll("button") : []),
    ...(canEnlarge ? [enlargedClose] : []),
    ...text.querySelectorAll(".shown-beside"),
  ]) {
    control.disabled = false;
  }
  undoButton.disabled = false;
  captureState(); // drawn disabled too: enabled once a sentence is there to capture at

  // ---- a book still being made (#724, LW-02) ---------------------------------------------
  // The audio job makes each chapter playable as soon as it is spoken (#723). The page
  // follows the job's events: when they name more playable chapters than the page holds, it
  // fetches the next one, drawn by the server as the page draws its chapters, and adds it at
  // the end of the text, the timeline and the chapter list. The book only grows at its end,
  // so nothing before moves; a chapter that does not continue the page's chunks (the book
  // was made again meanwhile) reloads the page instead. At the end of the last chapter the
  // player waits, says so, and goes on by itself once the next chapter is there, unless the
  // person moved meanwhile.
  function grow() {
    const status = document.getElementById("growing-status");
    const waiting = document.getElementById("waiting");
    const outline = document.getElementById("outline");
    const ticks = document.querySelector(".timeline .ticks");
    let rows = data.growing.planned; // {index, title, chapter, state}
    let running = Boolean(data.growing.events);
    let wanted = chapters.length; // chapters the job says are playable
    let held = false; // the player stopped at the end of the last chapter, waiting

    function later() {
      return rows.some((row) => row.chapter === null && row.state === "generating");
    }

    function showWaiting(on) {
      held = on;
      waiting.hidden = !on;
      // set while shown, so the status is said (a hidden region is not)
      waiting.textContent = on ? tr("player.waiting_next") : "";
    }

    function drawRow(row) {
      const item = outline.querySelector(`li.chapter-later[data-index="${row.index}"]`);
      // a chapter the server has and this page not yet: it stays a row until it is added
      if (!item || row.chapter >= chapters.length) return;
      if (row.chapter === null) {
        const said = row.state === "missing" ? tr("player.missing") : tr("player.generating");
        item.querySelector(".chapter-state").textContent = said;
        return;
      }
      const button = document.createElement("button");
      button.type = "button";
      button.className = "chapter-button";
      button.dataset.chapter = String(row.chapter);
      button.lang = text.lang;
      const title = made("span", "ot", row.title);
      const at = made("span", "oc", clockOf(chapters[row.chapter].start));
      button.append(title, at);
      const fresh = document.createElement("li");
      fresh.append(button);
      item.replaceWith(fresh);
      chapterButton(button);
      chapterButtons = [...outline.querySelectorAll(".chapter-button")];
    }

    function add(part) {
      const n = chapters.length;
      if (part.first !== chunks.length || part.audiobook !== data.audiobook) {
        location.reload(); // not the book this page holds any more
        return;
      }
      const holder = document.createElement("template");
      holder.innerHTML = part.html; // drawn by the server, as the page's own chapters
      const section = holder.content.firstElementChild;
      text.append(section);
      laidOut(section);
      figuresIn(section);
      drawTex(section);
      watchMaths(section);
      for (const button of section.querySelectorAll(".shown-beside")) button.disabled = false;
      takeItems(part.pane, part.shows, part.silent, part.items); // its figures and tables for the pane (#2304)
      if (stripList && part.strip) {
        holder.innerHTML = part.strip; // the strip's items of its notes (#2309)
        stripList.append(holder.content);
        takeNotes(part.notes);
      }
      takeSkips(part.notes); // its notes are skipped too (#2307)
      chapters.push(part.chapter);
      chunks.push(...part.chunks);
      part.sentences.forEach((first) => firstOf.push(first));
      order = [...new Set(chunks.map((chunk) => chunk[3]))];
      place = new Map(order.map((id, at) => [id, at]));
      timeline.max = String(part.duration);
      total = clockOf(part.duration);
      ticks.replaceChildren(
        ...part.ticks.slice(1).map((at) => {
          const line = document.createElementNS(ticks.namespaceURI, "line");
          for (const [name, value] of [["x1", at], ["x2", at], ["y1", "0"], ["y2", "8"]]) {
            line.setAttribute(name, value);
          }
          return line;
        }),
      );
      if (part.growing) rows = part.growing.planned;
      else {
        // the book is done: its record names the chapter's row
        const row = rows.find((each) => each.index === part.index);
        if (row) Object.assign(row, { chapter: n, state: "ready" });
      }
      for (const row of rows) drawRow(row);
      if (!part.captures_off) {
        captures = part.captures;
        sortCaptures();
        drawCaptures();
      }
      if (loaded >= 0) showChapter(loaded);
      showTime(bookTime(), true);
      status.textContent = `${tr("player.chapter_ready", { n: n + 1 })} ${part.chapter.title}`;
      // waiting at the end of the chapter before it: go on into it
      if (held && audio.ended && loaded === n - 1) {
        showWaiting(false);
        seek(n, chapters[n].start, true, true);
      }
    }

    // one fetch at a time; a call while one runs gets that one, which goes on as long as
    // `wanted` says more chapters are playable
    let busy = null;
    function more() {
      busy ??= fetchMore().finally(() => {
        busy = null;
      });
      return busy;
    }
    async function fetchMore() {
      while (chapters.length < wanted) {
        let part;
        try {
          const answer = await fetch(data.growing.chapter + chapters.length, {
            credentials: "same-origin",
          });
          if (!answer.ok) break; // not there (yet): the next event asks again
          part = await answer.json();
        } catch {
          break; // the server is away: app.js says so for the stream
        }
        add(part);
      }
    }

    async function ended(job) {
      running = false;
      if (job.state === "done") wanted = Infinity; // every chapter there is, until a 404
      if (busy) await busy; // a fetch started before the end: then one for what is left
      for (;;) {
        const before = chapters.length;
        await more();
        if (chapters.length === before) break;
      }
      wanted = chapters.length;
      for (const row of rows) {
        if (row.chapter === null) {
          row.state = "missing";
          drawRow(row);
        }
      }
      if (held) showWaiting(false);
    }

    // a play or a move by the person ends the wait: the player follows them from there
    for (const type of ["play", "seeking"]) {
      audio.addEventListener(type, () => {
        if (held) showWaiting(false);
      });
    }
    if (running) {
      window.follow(
        data.growing.events,
        (progress) => {
          const playable = (progress.playable || []).length;
          if (playable > wanted) {
            wanted = playable;
            more();
          }
        },
        ended,
      );
    }
    return {
      coming: () => running && later(),
      wait: () => showWaiting(true),
    };
  }

  // While a Regenerate makes its first chapter, this page still plays the earlier audiobook
  // (#2466). Follow the job's events until that first chapter is ready, then say so in the
  // note with a Reload button and close the stream so the page holds no connection (#2500).
  function watchRegenerating() {
    const note = document.getElementById("regenerating-note");
    const url = data.regenerating?.events;
    if (!note || !url) return;
    note.setAttribute("aria-live", "polite");
    const events = new EventSource(url);
    let closed = false;
    function stop() {
      if (closed) return;
      closed = true;
      events.close();
    }
    function ready() {
      stop();
      const reload = document.createElement("button");
      reload.type = "button";
      reload.className = "sm";
      reload.id = "regenerating-reload";
      reload.textContent = tr("regenerate.reload");
      reload.addEventListener("click", () => location.reload());
      note.replaceChildren(tr("regenerate.first_ready"), " ", reload);
    }
    function check(progress) {
      if (!progress) return;
      if (progress.ready != null || (progress.playable || []).length > 0) ready();
    }
    events.addEventListener("snapshot", (event) => {
      const job = JSON.parse(event.data);
      if (job.state === "done") ready();
      else if (job.state !== "running") {
        stop();
        note.hidden = true;
      } else {
        check(job.progress);
      }
    });
    events.addEventListener("progress", (event) => check(JSON.parse(event.data)));
    events.addEventListener("end", (event) => {
      const job = JSON.parse(event.data);
      if (job.state === "done") ready();
      else {
        stop();
        note.hidden = true;
      }
    });
    events.addEventListener("error", () => {
      if (events.readyState === EventSource.CLOSED) stop();
    });
    window.addEventListener("pagehide", stop, { once: true });
  }

  // the offer to continue: it moves there and plays on (#2624). A browser that refuses to
  // start sound by itself leaves the page there, paused, with the focus on Play.
  const resume = document.getElementById("resume");
  if (resume) {
    const done = (message) => {
      resume.remove();
      play.focus();
      say(message);
    };
    document.getElementById("resume-continue").addEventListener("click", (event) => {
      const c = Number(event.currentTarget.dataset.chapter);
      const time = Number(event.currentTarget.dataset.time);
      if (!(c >= 0 && c < chapters.length) || !Number.isFinite(time)) return;
      followAgain();
      jumped();
      jumpedTo(-1);
      highlight(heard(chunkAt(time)), time);
      seek(c, time, true);
      reveal(marked);
      const title = chapters[c].title;
      done(`${tr("player.chapter", { n: c + 1, total: chapters.length })} ${title}`);
    });
    document.getElementById("resume-start").addEventListener("click", () => {
      jumped();
      jumpedTo(-1);
      highlight(-1);
      seek(0, chapters[0].start, false);
      done(`${tr("player.chapter", { n: 1, total: chapters.length })} ${chapters[0].title}`);
    });
    // drawn disabled: a click before this script ran would be lost (#350)
    for (const id of ["resume-continue", "resume-start"]) {
      document.getElementById(id).disabled = false;
    }
  }
  // "Continue listening" on the rail's shelf (#389, D-664) comes as #continue: the offer is
  // taken at once, so the page opens at the saved time and plays on. Pressed on this page
  // itself, where nothing loads, it plays on from the page's own place (#2624).
  function continued(here) {
    if (location.hash !== "#continue") return;
    history.replaceState(null, "", location.pathname + location.search);
    if (resume?.isConnected) document.getElementById("resume-continue").click();
    else if (here) {
      if (!isPlaying()) play.click();
      followAgain();
      reveal(marked);
      play.focus();
    }
  }
  continued(false);
  window.addEventListener("hashchange", () => continued(true));

  // "Listen from here" on the Captures page (#398) comes as #capture-<id>: the page opens at
  // that capture's sentence, paused as ever (D-300); one this audiobook does not read moves
  // nothing
  const asked = /^#capture-([0-9a-f]{16})$/.exec(location.hash);
  if (asked) {
    history.replaceState(null, "", location.pathname + location.search);
    const wanted = captures.find((capture) => capture.id === asked[1] && capture.state === "found");
    if (wanted && chunks[wanted.chunk]) {
      resume?.remove();
      playFrom(wanted.chunk, false);
      play.focus();
    }
  }
}

// ---- an area that folds to a bar (#2299; the footnote strip's too, #2310) -------------------
// Its head's Minimise button folds the area into a thin bar of its name, whose button brings
// it back (spec #2294 decision 19). The focus goes to the button that took the pressed one's
// place, so it is never lost to the page. The state lasts for the page; the page may draw an
// area minimised (decisions 8 and 16), which restores like any other. After each change it
// calls `changed(minimised, chosen)`. A change the page makes by itself, a start state,
// passes `chosen` false; every other is the listener's choice, which `chosen()` then tells
// (#2302) and the page keeps (#2317); so is a choice the page was drawn with, its
// `data-kept`. `toggle()` is its key's, G or B (#2319): the focus stays where it is, unless
// what held it folded away; then it goes where a press of the button that folded it away
// would have put it, so it is never lost to the page. `reset(minimised)` is Reset layout's
// (#2322): the start state given, and no choice made, the focus kept the same way.
function foldable(area, changed) {
  const minimise = area?.querySelector(".area-minimise");
  const restore = area?.querySelector(".area-restore");
  if (!minimise || !restore) return null;
  let made = area.dataset.kept !== undefined; // the listener folded or restored the area
  function set(minimised, chosen = true) {
    if (chosen) made = true;
    area.classList.toggle("minimised", minimised);
    changed?.(minimised, chosen);
  }
  minimise.addEventListener("click", () => {
    set(true);
    restore.focus();
  });
  restore.addEventListener("click", () => {
    set(false);
    minimise.focus();
  });
  function keepingFocus(minimised, chosen) {
    const held = document.activeElement;
    set(minimised, chosen);
    if (held && area.contains(held) && !held.getClientRects().length) {
      (minimised ? restore : minimise).focus();
    }
  }
  function toggle() {
    keepingFocus(!area.classList.contains("minimised"), true);
  }
  function reset(minimised) {
    made = false;
    keepingFocus(minimised, false);
  }
  minimise.disabled = false; // drawn disabled until now (#350)
  restore.disabled = false;
  return { set, toggle, reset, minimised: () => area.classList.contains("minimised"), chosen: () => made };
}

// How the listener left an area beside the text, the figures pane or the footnote strip, is
// kept in a cookie of its own for every document and the next start (#2317, #2318, spec
// #2294 decision 22; PUT /api/v1/player/layout), one route for both. Every change to an
// area, by its buttons, its handle's keys and pointer, goes through its `keeper()`: its
// state at once (`keep(true)`), a size once a drag ends or the keys rest for 0.4 s
// (`keep(false)`). `area` names it to the route, `most` is the largest whole percent of the window it may
// keep, `fold` is its foldable() and `size()` gives its resizable(). One request after the
// other, so the last choice is the one kept; one not kept is only not offered next time,
// nothing to tell. `forget()` is Reset layout's (#2322): both areas' choices go, also those
// still waiting or on their way, and the request outlives the page, whose menu leads to
// Settings too. It settles as the request does, as that one was asked for.
function layoutStore() {
  const route = "/api/v1/player/layout";
  const waiting = {}; // by area
  let sent = Promise.resolve();
  function keeper(area, most, fold, size) {
    return function keep(now) {
      clearTimeout(waiting[area]);
      if (!now) {
        waiting[area] = setTimeout(() => keep(true), 400);
        return;
      }
      // the size as the cookie keeps it: a whole percent of the window, at most the area's own
      const share = size()?.kept() ?? null;
      const body = {
        area,
        state: fold?.minimised() ? "minimised" : "shown",
        size: share === null ? null : Math.min(Math.max(Math.round(share), 1), most),
      };
      sent = sent.then(() => send(route, json("PUT", body)).catch(() => {}));
    };
  }
  function forget() {
    for (const timer of Object.values(waiting)) clearTimeout(timer);
    const gone = sent.then(() => send(route, { method: "DELETE", keepalive: true }));
    sent = gone.catch(() => {});
    return gone;
  }
  return { keeper, forget };
}

// ---- an area's handle (#2301; the footnote strip's too, #2312) -----------------------------
// The handle on an area's edge toward the text sizes the area (spec #2294 decision 19): a
// pointer drag, or the arrow keys while it has the focus, 16 px a press and 64 px with
// Shift; Home and End give the smallest and the largest size, a double-click the default,
// and Enter folds the area or brings it back, the focus staying on the handle. The arrows of
// the other axis move nothing, neither the sentence nor the page, so the page keeps
// following the voice. The text lies before the handle (left of the pane, above the strip):
// the area grows as the handle moves toward it.
// The size is held as the area's share of the window in percent, the listener's proportion
// in a window of another size, which #2317 remembers: `share` is the one the page starts
// from, null for the default, and `chosen(settled)` hears of each size the listener gives,
// `settled` once a drag ends or a double-click resets it, not on each press of a key. It
// is drawn between the limits that `limits()` gives for the window as it is now,
// {min, max, initial} in px, or null while the area does not stand beside the text.
// `draw(px)` sizes the area. The handle's values are the shares of the window in percent;
// while the area is folded it says so.
function resizable(handle, fold, { limits, draw, share: kept = null, chosen }) {
  if (!handle) return null;
  const vertical = handle.getAttribute("aria-orientation") === "vertical";
  const [toward, away] = vertical ? ["ArrowLeft", "ArrowRight"] : ["ArrowUp", "ArrowDown"];
  const across = vertical ? ["ArrowUp", "ArrowDown"] : ["ArrowLeft", "ArrowRight"];
  const whole = () => (vertical ? document.documentElement.clientWidth : document.documentElement.clientHeight);
  const percent = (px) => String(Math.round((px / whole()) * 100));
  let share = kept; // the listener's share of the window; null: the default size
  let size = 0; // the size drawn, in px
  let drawn = "";

  function within(px, limit) {
    return Math.min(Math.max(px, limit.min), Math.max(limit.min, limit.max));
  }
  function update() {
    const limit = limits();
    if (limit) {
      size = within(share === null ? limit.initial : (share / 100) * whole(), limit);
      if (`${size}` !== drawn) draw(size);
      drawn = `${size}`;
      handle.setAttribute("aria-valuemin", percent(limit.min));
      handle.setAttribute("aria-valuemax", percent(Math.max(limit.min, limit.max)));
      handle.setAttribute("aria-valuenow", percent(size));
    }
    if (fold?.minimised()) handle.setAttribute("aria-valuetext", handle.dataset.minimised);
    else handle.removeAttribute("aria-valuetext");
  }
  function reset() {
    share = null;
    update();
  }
  // a move brings a folded area back first
  function to(px) {
    if (fold?.minimised()) fold.set(false);
    const limit = limits();
    if (!limit) return;
    share = (within(px, limit) / whole()) * 100;
    update();
  }

  handle.addEventListener("keydown", (event) => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    const key = event.key;
    const step = event.shiftKey ? 64 : 16;
    const target = { [toward]: size + step, [away]: size - step, Home: 0, End: Infinity }[key];
    if (target !== undefined) {
      to(target);
      chosen?.(false);
    } else if (key === "Enter") {
      if (!event.repeat && fold) fold.set(!fold.minimised());
    } else if (!across.includes(key)) return;
    event.preventDefault();
  });

  // a drag: the pointer is the handle's until it lets go, and no text is selected meanwhile
  let start = null;
  handle.addEventListener("mousedown", (event) => event.preventDefault()); // no selection starts
  handle.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    handle.focus();
    handle.setPointerCapture(event.pointerId);
    start = { at: vertical ? event.clientX : event.clientY, size };
    handle.classList.add("dragged");
    document.documentElement.classList.add(vertical ? "resizing-x" : "resizing-y");
  });
  handle.addEventListener("pointermove", (event) => {
    if (!start) return;
    const at = vertical ? event.clientX : event.clientY;
    if (at !== start.at) start.moved = true;
    to(start.size + start.at - at);
  });
  function letGo() {
    if (start?.moved) chosen?.(true);
    start = null;
    handle.classList.remove("dragged");
    document.documentElement.classList.remove("resizing-x", "resizing-y");
  }
  handle.addEventListener("pointerup", letGo);
  handle.addEventListener("pointercancel", letGo);
  handle.addEventListener("lostpointercapture", letGo);
  handle.addEventListener("dblclick", () => {
    if (fold?.minimised()) fold.set(false);
    reset();
    chosen?.(true);
  });

  handle.tabIndex = 0; // drawn disabled until now (#350)
  handle.removeAttribute("aria-disabled");
  update();
  return {
    update,
    reset, // to the default size (#2322)
    // the listener's share of the window in percent, null for the default (#2317)
    kept: () => share,
  };
}

// ---- the context panel (#393): Changes, Chapters and Captures (#397) --------------------------
// Closed until P or its button at every width, and never remembered (#2302, spec #2294
// decision 23). From 1700 px it opens beside the figures pane; below, it opens over the pane,
// takes the focus, and Esc or its button closes it and gives the focus back. The focus never
// reaches what it covers: when the focus leaves it, it closes (#444).
function contextPanel() {
  const listen = document.getElementById("listen");
  const panel = document.getElementById("context");
  const toggle = document.getElementById("panel-toggle");
  const close = document.getElementById("panel-close");
  if (!listen || !panel || !toggle || !close) return;
  const wide = window.matchMedia("(min-width: 1700px)");
  const tabs = [...panel.querySelectorAll('[role="tab"]')];
  let open = false;

  function show() {
    listen.classList.toggle("panel-open", open);
    toggle.setAttribute("aria-expanded", String(open));
    const name = open ? toggle.dataset.hide : toggle.dataset.show;
    toggle.setAttribute("aria-label", name);
    toggle.title = name;
  }

  function selected() {
    return tabs.find((tab) => tab.getAttribute("aria-selected") === "true") || tabs[0];
  }

  // the button and Esc give the focus to the toggle when the panel closes (#444); P keeps it
  // where it is, so Space and the arrows go on acting on the player (#461). If the focus is
  // in the panel when P closes it, it goes back where it was when P opened the panel, or to
  // the page if that was nowhere, never to the toggle, where Space would open the panel
  // again (#489); with no such place (the panel opened by its button) it goes to the
  // toggle.
  let before = null; // the element focused when P opened the panel, or null
  function set(now, keep = false) {
    const active = document.activeElement;
    const inside = panel.contains(active);
    const back = before;
    if (!keep || !now) before = null;
    else if (!inside) before = active;
    open = now;
    show();
    if (now && !wide.matches) selected().focus();
    if (now || !inside) return;
    if (!keep || back === null) toggle.focus();
    else if (back.isConnected && back !== document.body && !panel.contains(back)) back.focus();
    else active.blur();
  }

  toggle.addEventListener("click", () => set(toggle.getAttribute("aria-expanded") !== "true"));
  // the Close button gives the focus to the toggle (#444), also where a click gives a button
  // no focus, as in Safari, so the focus was never inside the panel (#498)
  close.addEventListener("click", () => {
    set(false);
    toggle.focus();
  });
  // over the page the panel covers its own button, so the focus leaves it only by the keys
  // or to elsewhere: it closes, and the focus stays where it went. A press inside it is no
  // leaving, though the focus may go to the page (a press on its text, or in Safari on its
  // buttons, #447); the next move of the focus outside it closes it then.
  let pressing = false; // a pointer went down inside the panel and is not up yet
  panel.addEventListener("pointerdown", () => {
    pressing = true;
  });
  // the press ends with the pointer, and also when it can no longer be one: a key, a
  // context menu, or the window losing the focus (#394)
  function released() {
    pressing = false;
  }
  for (const type of ["pointerup", "pointercancel", "contextmenu", "blur"]) {
    window.addEventListener(type, released);
  }
  window.addEventListener("keydown", released, true);
  function left(to) {
    if (wide.matches || !open || pressing || panel.contains(to)) return;
    open = false;
    show();
  }
  // to nowhere (Tab past its last control reaches the browser's own bar) or to the page
  panel.addEventListener("focusout", (event) => left(event.relatedTarget));
  document.addEventListener("focusin", (event) => left(event.target));
  panel.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !wide.matches && open) {
      event.preventDefault();
      set(false);
    }
  });
  // a window narrowed under 1700 px would put the open panel over the pane, maybe over the
  // focus: it closes, as Esc does; widened, it stays open beside the pane
  wide.addEventListener?.("change", () => {
    if (!wide.matches && open) set(false);
  });

  // the tabs: one tab stop; the arrow keys, Home and End move between them (APG tabs)
  function choose(tab, focus) {
    for (const other of tabs) {
      const on = other === tab;
      other.setAttribute("aria-selected", String(on));
      other.tabIndex = on ? 0 : -1;
      document.getElementById(other.getAttribute("aria-controls")).hidden = !on;
    }
    if (focus) tab.focus();
  }
  for (const tab of tabs) {
    tab.addEventListener("click", () => choose(tab, false));
    tab.addEventListener("keydown", (event) => {
      const at = tabs.indexOf(tab);
      const to = {
        ArrowRight: (at + 1) % tabs.length,
        ArrowLeft: (at - 1 + tabs.length) % tabs.length,
        Home: 0,
        End: tabs.length - 1,
      }[event.key];
      if (to === undefined) return;
      event.preventDefault();
      choose(tabs[to], true);
    });
  }
  show();
  for (const control of [toggle, close, ...tabs]) control.disabled = false;
  const capturesTab = document.getElementById("tab-captures");
  return {
    byKey: () => set(toggle.getAttribute("aria-expanded") !== "true", true),
    // as P closes it (#2322)
    close: () => {
      if (open) set(false, true);
    },
    // the Captures tab, the panel open: as P opens it, so the focus comes back where it was
    show: () => {
      if (capturesTab) choose(capturesTab, false);
      if (toggle.getAttribute("aria-expanded") !== "true") set(true, true);
    },
  };
}

// ---- the page's menu buttons (#2320, #2470) -----------------------------------------------
// The APG menu button, one code for the View menus and the figures pane items' Capture menu:
// Enter, Space and ArrowDown open the menu on its first item, ArrowUp on its last; the arrows
// wrap, Home and End go to the ends; Esc closes it and gives the focus back to the button,
// also with the focus outside the open menu, as in Safari after a click on the button, which
// gives it no focus (#699); Tab closes it and the browser moves on from the button. A press
// outside closes it; a press inside keeps it open, though Safari moves the focus out to the
// page on a press there (#699). A chosen item gives the focus to the button and closes the
// menu before `choose(item, button)` acts, so an item that takes the focus itself (the side
// panel over the pane, Focus listening) keeps it. One menu may serve many buttons, so
// `opened` readies it for the button it opens from (`show`), and `inside(target)` says what belongs
// to the open menu and its button. `shut()` closes it and moves no focus.
const MENU_ITEMS = '[role="menuitem"], [role="menuitemcheckbox"]';

function menuButton(menu, { choose, opened = () => {}, inside }) {
  let from = null; // the button the menu was last opened from
  const items = () => [...menu.querySelectorAll(MENU_ITEMS)];
  const open = () => !menu.hidden;
  function show(button, now, focus = null) {
    if (now && from && from !== button) from.setAttribute("aria-expanded", "false");
    if (now) from = button;
    if (now) opened(button);
    menu.hidden = !now;
    from?.setAttribute("aria-expanded", String(now));
    if (now && focus === "first") items()[0]?.focus();
    else if (now && focus === "last") items().at(-1)?.focus();
  }
  function close() {
    from?.focus();
    show(from, false);
  }
  // the button's own keys and press, wherever its listeners sit
  function pressed(button) {
    if (open() && from === button) show(button, false);
    else show(button, true, "first");
  }
  function keyed(button, event) {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    event.preventDefault();
    show(button, true, event.key === "ArrowDown" ? "first" : "last");
  }
  menu.addEventListener("keydown", (event) => {
    const list = items();
    const at = list.indexOf(document.activeElement);
    const last = list.length - 1;
    const to = { ArrowDown: at < last ? at + 1 : 0, ArrowUp: at > 0 ? at - 1 : last, Home: 0, End: last }[event.key];
    if (to !== undefined) {
      event.preventDefault();
      list[to].focus();
    } else if (event.key === "Escape") {
      event.preventDefault(); // Esc closes the menu only
      close();
    } else if (event.key === "Tab") {
      close(); // not prevented: the browser moves on from the button, either way
    } else if (event.key === " " && event.target instanceof HTMLAnchorElement) {
      event.preventDefault(); // Space chooses the Settings link as Enter does
      event.target.click();
    }
  });
  menu.addEventListener("click", (event) => {
    const item = event.target instanceof Element ? event.target.closest(MENU_ITEMS) : null;
    if (!item || !menu.contains(item) || item instanceof HTMLAnchorElement) return;
    const button = from;
    close();
    choose(item, button);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || event.defaultPrevented || !open()) return;
    event.preventDefault();
    close();
  });
  let pressedInside = false;
  document.addEventListener("pointerdown", (event) => {
    pressedInside = open() && inside(event.target);
    if (open() && !pressedInside) show(from, false);
  });
  document.addEventListener("pointerup", () => {
    pressedInside = false;
  });
  document.addEventListener("focusout", (event) => {
    if (!open() || pressedInside || !inside(event.target)) return;
    if (event.relatedTarget && !inside(event.relatedTarget)) show(from, false);
  });
  return {
    pressed,
    keyed,
    shut: () => {
      if (open()) show(from, false);
    },
    open,
    button: () => from,
  };
}

// ---- a View button (#2320, spec #2294 decision 21) -----------------------------------------
// The sheet's menu holds every view switch of the page, so a browser, which has no window
// menu, has them too; Focus listening has a button of its own (#2323). `name` is what their
// ids start with. `act[view]` runs what the item's key runs. A switch's check is read from its
// area itself (the pane's and the strip's state class, the panel toggle's aria-expanded), so
// it follows every change, whatever made it: a key, a button, a handle, a start state or a
// menu (decision 19). It is a menu button of the page (`menuButton`). The function returned
// shuts the menu and moves no focus.
function viewMenu(name, act) {
  const button = document.getElementById(`${name}-button`);
  const menu = document.getElementById(`${name}-menu`);
  if (!button || !menu) return () => {};
  const wrap = button.parentElement;
  const unfolded = (area) => !area.classList.contains("minimised");
  const switches = [
    ["figures", document.getElementById("figures"), "class", unfolded],
    ["footnotes", document.getElementById("footnotes"), "class", unfolded],
    ["panel", document.getElementById("panel-toggle"), "aria-expanded", (toggle) => toggle.getAttribute("aria-expanded") === "true"],
  ];
  function sync() {
    for (const [view, node, , on] of switches) {
      const item = menu.querySelector(`[data-view="${view}"]`);
      if (item && node) item.setAttribute("aria-checked", String(on(node)));
    }
  }
  const watch = new MutationObserver(sync);
  for (const [, node, attribute] of switches) {
    if (node) watch.observe(node, { attributes: true, attributeFilter: [attribute] });
  }
  sync();

  const menus = menuButton(menu, {
    // a narrow window may wrap the button to the row's start: the menu moves right to stay in
    opened: () => {
      menu.style.right = "";
      menu.hidden = false;
      const left = menu.getBoundingClientRect().left;
      if (left < 8) menu.style.right = `${left - 8}px`;
    },
    inside: (target) => wrap.contains(target),
    // the Settings link goes where it points
    choose: (item) => act[item.dataset.view]?.(),
  });
  button.addEventListener("click", () => menus.pressed(button));
  button.addEventListener("keydown", (event) => menus.keyed(button, event));
  // drawn disabled until now (#350); the Settings link works without the script
  for (const control of [button, ...menu.querySelectorAll("button")]) control.disabled = false;
  return menus.shut;
}

// ---- the paper's own terms (#1706) ---------------------------------------------------------
// Over a printed short form of a term the paper defines, a tooltip shows the glossary panel's
// row of its term: on hover, and on a tap or click, which also plays the sentence as ever.
// It stays while the pointer moves onto it, and Esc closes it (WCAG 1.4.13). Sentences are
// no tab stops (D-298): the keyboard reaches the same rows in the Glossary tab.
function termTips() {
  const text = document.getElementById("text");
  const strip = document.getElementById("footnotes-list");
  const tip = document.getElementById("term-tip");
  const sheet = tip && tip.offsetParent ? tip.offsetParent : document.querySelector(".sheet");
  if (!text || !tip || !sheet) return;
  let leaving = 0;
  function show(term) {
    const row = document.getElementById(`glossary-term-${term.dataset.term}`);
    if (!row) return;
    clearTimeout(leaving);
    tip.replaceChildren();
    for (const part of row.children) {
      const copy = tip.appendChild(document.createElement(part.tagName === "DT" ? "b" : "span"));
      copy.className = part.className;
      if (part.lang) copy.lang = part.lang;
      copy.textContent = part.textContent;
    }
    tip.hidden = false;
    const box = sheet.getBoundingClientRect();
    const at = term.getBoundingClientRect();
    const left = Math.min(at.left - box.left - sheet.clientLeft, sheet.clientWidth - tip.offsetWidth);
    tip.style.left = `${Math.max(0, left)}px`;
    // a term in the footnote strip (#2459) gets its box above it: below, the strip's foot
    // and the dock would cover it
    const top = strip && strip.contains(term) ? at.top - tip.offsetHeight - 6 : at.bottom + 6;
    tip.style.top = `${top - box.top - sheet.clientTop}px`;
  }
  function hide() {
    clearTimeout(leaving);
    tip.hidden = true;
  }
  function later() {
    clearTimeout(leaving);
    leaving = setTimeout(hide, 300);
  }
  const termOf = (event) => (event.target instanceof Element ? event.target.closest(".term") : null);
  // the strip draws a note with the text's own term marks, so they explain the same (#2459)
  for (const where of strip ? [text, strip] : [text]) {
    where.addEventListener("pointerover", (event) => {
      const term = termOf(event);
      if (term && event.pointerType === "mouse") show(term);
    });
    where.addEventListener("pointerout", (event) => {
      const term = termOf(event);
      if (term && !term.contains(event.relatedTarget)) later();
    });
    where.addEventListener("click", (event) => {
      const term = termOf(event);
      if (term) show(term);
    });
  }
  tip.addEventListener("pointerover", () => clearTimeout(leaving));
  tip.addEventListener("pointerout", (event) => {
    if (!tip.contains(event.relatedTarget)) later();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !tip.hidden) hide();
  });
  // a tap elsewhere closes it
  document.addEventListener("pointerdown", (event) => {
    if (!tip.hidden && !tip.contains(event.target) && !termOf(event)) hide();
  });
}

document.addEventListener("DOMContentLoaded", readAlong);
