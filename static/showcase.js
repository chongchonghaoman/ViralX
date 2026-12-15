(() => {
  "use strict";

  const references = {
    light: {
      id: "7472915751167446303", author: "apieceofmyglamhome", title: "照画灯的日与夜",
      insight: "同一面墙，白天和夜里各拍一次",
      reason: "手持展示后把灯装上画框。第 5.2 秒，遥控器入画。最后切到夜景，画上只留两束光。",
    },
    keys: {
      id: "7480833621142654250", author: "exotichippo", title: "磁轴键盘改装实录",
      insight: "先看换了什么，再听两把键盘的差别",
      reason: "黑色键盘开场，拆开后近拍轴体和外壳。约第 33 秒起，黑白两把键盘交替出现。打开声音，听敲击声的变化。",
      product: ["磁轴键盘", "外观细节，打字实录", ""],
    },
    coffee: {
      id: "7277601569015713067", author: "tannercolson", title: "从磨豆到一杯浓缩",
      insight: "从手里的刀盘，一直拍到咖啡落杯",
      reason: "先用近景交代刀盘和机身，再跟着咖啡豆走。粉杯接住咖啡粉，手柄接着入镜，最后给萃取留出完整的几秒。",
      product: ["家用咖啡磨豆机", "刀盘细节，研磨过程", ""],
    },
  };

  // Read the same timecodes, actions and voice lines that the user downloads.
  function parseScript(markdown) {
    const [mainScript] = markdown.split(/^###\s+可选优化\s*$/m, 1);
    const [intro, ...sections] = mainScript.split(/^#### 镜 /m);
    const shots = sections.map((section) => {
      const [heading, ...lines] = section.split("\n");
      const [number, time, title] = heading.split(" · ");
      const fields = {};
      for (const line of lines) {
        const match = /^- \*\*(.+?)\*\* (.+)/.exec(line);
        if (match) fields[match[1]] = match[2];
      }
      const [start, end] = time.split("–").map(parseFloat);
      return { number, start, end, time, title, fields };
    });
    return { markdown, idea: intro.split("\n")[2], shots };
  }

  function mount(openScript) {
    const root = document.querySelector(".showcase");
    const deck = root.querySelector(".reel-deck");
    const reels = Array.from(root.querySelectorAll("[data-reel]"));
    const chapter = document.querySelector("#evidence");
    const picker = Array.from(chapter.querySelectorAll("[data-sample]"));
    const cuts = chapter.querySelector(".cut-list");
    const rail = chapter.querySelector(".cut-track path");
    const control = document.getElementById("play-cuts");
    const clock = chapter.querySelector(".cut-clock");
    const status = document.getElementById("sample-status");
    const { gsap, ScrollTrigger, DrawSVGPlugin } = window;
    const samples = new Map();
    const position = {
      prev: { xPercent: -62, yPercent: 5, rotation: -9, scale: 0.89 },
      active: { xPercent: 0, yPercent: 0, rotation: 0, scale: 1 },
      next: { xPercent: 62, yPercent: 5, rotation: 9, scale: 0.89 },
    };
    let active = reels.findIndex((reel) => reel.dataset.slot === "active");
    let motion = false;
    let currentCut = 0;
    let playback;
    let railTween;
    let videoFrame;
    const selected = () => samples.get(reels[active].dataset.reel);
    const currentVideo = () => reels[active].querySelector("video");
    const refresh = () => ScrollTrigger?.refresh();

    function drawRail(progress = currentCut / cuts.childElementCount) {
      railTween?.kill();
      if (motion && DrawSVGPlugin) {
        railTween = gsap.to(rail, { drawSVG: `${progress * 100}%`, duration: 0.38, ease: "power3.out" });
      } else {
        rail.style.strokeDasharray = `${progress * rail.getTotalLength()} 900`;
      }
    }

    function setPlaying(playing) {
      control.setAttribute("aria-pressed", String(playing));
      control.querySelector("span").textContent = playing ? "暂停分镜" : "播放分镜";
      chapter.querySelector(".cut-view").setAttribute("aria-live", playing ? "off" : "polite");
      cancelAnimationFrame(videoFrame);
      if (!playing) {
        playback?.pause();
        currentVideo().pause();
      }
    }

    // Drive the transcript from the media clock, including buffering and seeks.
    function playCuts() {
      railTween?.kill();
      setPlaying(true);
      const clip = currentVideo();
      function tick() {
        if (clip.paused || clip !== currentVideo()) return;
        playback?.time(clip.currentTime, false);
        videoFrame = requestAnimationFrame(tick);
      }
      clip.play().then(tick).catch(error => {
        if (clip === currentVideo() && error.name !== "AbortError") setPlaying(false);
      });
    }
    for (const clip of deck.querySelectorAll("video")) clip.addEventListener("ended", () => {
      if (clip !== currentVideo()) return;
      playback?.progress(1, false);
      setPlaying(false);
    });

    function displayClock(seconds) {
      const total = selected().shots.at(-1).end;
      const time = `${seconds.toFixed(1)} s / ${total.toFixed(1)} s`;
      if (clock.textContent !== time) clock.textContent = time;
    }

    // Each segment has the same hit area. Its playhead takes the shot's actual duration.
    function buildPlayback() {
      if (!gsap) return;
      playback?.kill();
      setPlaying(false);
      playback = gsap.timeline({
        paused: true,
        onComplete() {
          setPlaying(false);
          drawRail(1);
        },
        onUpdate() {
          const seconds = this.time();
          const shots = selected().shots;
          const index = shots.findIndex((shot) => shot.end > seconds);
          const next = index < 0 ? shots.length - 1 : index;
          if (next !== currentCut) chooseCut(next, true, true);
          displayClock(seconds);
        },
      });
      const shots = selected().shots;
      shots.forEach(({ start, end }, i) => {
        const duration = end - start;
        if (DrawSVGPlugin && motion) {
          playback.fromTo(rail, { drawSVG: `${i * 100 / shots.length}%` }, {
            drawSVG: `${(i + 1) * 100 / shots.length}%`, ease: "none", duration, immediateRender: false,
          }, start);
        } else {
          playback.to({}, { duration }, start);
        }
      });
      control.parentElement.hidden = false;
    }

    function chooseCut(index, transition = true, fromPlayback = false) {
      const script = selected();
      if (!script) return;
      currentCut = index;
      const { time, title, fields } = script.shots[index];
      Array.from(cuts.children).forEach((item, i) => item.setAttribute("aria-pressed", String(index === i)));
      document.getElementById("cut-time").textContent = time;
      document.getElementById("cut-title").textContent = title;
      document.getElementById("cut-idea").textContent = script.idea;
      document.getElementById("cut-reference").textContent = (fields["原片参考"] || "").replace(/\s*\[VIDEO:[^\]]+\]/g, "");
      document.getElementById("cut-action").textContent = fields["机位与动作"];
      document.getElementById("cut-voice").textContent = fields["口播"];
      document.getElementById("cut-caption").textContent = fields["屏幕字幕"];
      document.getElementById("cut-edit").textContent = fields["剪辑要点"];
      if (!fromPlayback) {
        setPlaying(false);
        playback?.seek(script.shots[index].start);
        // Times in the Markdown round to milliseconds. Seek just inside the frame.
        const clip = currentVideo();
        if (index && !clip.readyState) clip.preload = "auto";
        if (index || clip.readyState || clip.currentTime) clip.currentTime = index ? script.shots[index].start + 0.0005 : 0;
        displayClock(script.shots[index].start);
      }
      if (!fromPlayback || !motion || !DrawSVGPlugin) drawRail();
      if (motion && transition) {
        gsap.fromTo(".cut-heading, .cut-details > div", { y: 7, opacity: 0.48 }, {
          y: 0, opacity: 1, duration: 0.32, stagger: 0.025, overwrite: true, clearProps: "opacity,transform",
        });
      }
    }

    function renderPreview() {
      const script = selected();
      if (!script) return;
      cuts.replaceChildren(...script.shots.map((shot, index) => {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = shot.number;
        button.setAttribute("aria-label", `镜 ${shot.number}，${shot.time}，${shot.title}`);
        button.addEventListener("click", () => chooseCut(index));
        return button;
      }));
      chapter.querySelector(".example-body").hidden = false;
      status.hidden = true;
      buildPlayback();
      chooseCut(0, false);
      refresh();
    }

    function selectReel(index) {
      const next = (index + reels.length) % reels.length;
      if (active === next) return;
      setPlaying(false);
      active = next;
      reels.forEach((reel, i) => {
        const slot = ["active", "next", "prev"][(i + reels.length - active) % reels.length];
        reel.dataset.slot = slot;
        reel.setAttribute("aria-label", `${i === active ? "查看" : "切换到"}${reel.dataset.title}脚本示例`);
        if (motion) {
          gsap.to(reel, { ...position[slot], opacity: 1, duration: 0.66, ease: "power4.out", overwrite: true });
        }
      });
      const { reel, title } = reels[active].dataset;
      picker.forEach((item) => item.setAttribute("aria-pressed", String(item.dataset.sample === reel)));
      document.getElementById("reel-link").textContent = `${title}分镜示例`;
      const credit = document.getElementById("reel-credit");
      credit.href = "/studio.html?clip=" + reel;
      credit.textContent = "查看 @" + references[reel].author + " 的 TikTok 原片与分镜 ↗";
      renderPreview();
      if (motion && selected() && root.getBoundingClientRect().bottom > 0 && root.getBoundingClientRect().top < innerHeight) {
        playCuts();
      }
    }

    function viewScript() {
      setPlaying(false);
      if (selected()) openScript(selected().markdown);
      else chapter.scrollIntoView({ block: "start" });
    }

    reels.forEach((reel, i) => {
      reel.addEventListener("click", () => i === active ? viewScript() : selectReel(i));
    });
    picker.forEach((item) => item.addEventListener("click", () => {
      selectReel(reels.findIndex((reel) => reel.dataset.reel === item.dataset.sample));
    }));
    root.querySelectorAll("[data-step]").forEach((button) => {
      button.addEventListener("click", () => selectReel(active + Number(button.dataset.step)));
    });
    root.addEventListener("keydown", (event) => {
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      event.preventDefault();
      selectReel(active + (event.key === "ArrowLeft" ? -1 : 1));
      if (event.target.matches(".reel")) reels[active].focus({ preventScroll: true });
    });
    let start;
    deck.addEventListener("touchstart", (event) => {
      start = event.touches.length === 1 ? event.touches[0] : null;
    }, { passive: true });
    deck.addEventListener("touchend", (event) => {
      if (!start) return;
      const dx = event.changedTouches[0].clientX - start.clientX;
      const dy = event.changedTouches[0].clientY - start.clientY;
      start = null;
      if (Math.abs(dx) < 36 || Math.abs(dx) <= Math.abs(dy)) return;
      if (event.cancelable) event.preventDefault();
      selectReel(active + (dx > 0 ? -1 : 1));
    }, { passive: false });
    document.getElementById("open-example").addEventListener("click", viewScript);
    control.addEventListener("click", () => {
      if (control.getAttribute("aria-pressed") === "true") return setPlaying(false);
      if (playback.progress() === 1) chooseCut(0, false);
      playCuts();
    });
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) setPlaying(false);
    });
    if (window.IntersectionObserver) {
      const observer = new IntersectionObserver(([entry]) => {
        if (!entry.isIntersecting) setPlaying(false);
      });
      observer.observe(chapter);
    }

    async function loadExamples() {
      try {
        const response = await fetch(chapter.dataset.samples);
        if (!response.ok) throw new Error("examples unavailable");
        const data = await response.json();
        for (const { dataset } of reels) samples.set(dataset.reel, parseScript(data[dataset.reel]));
        renderPreview();
      } catch {
        status.textContent = "脚本示例暂时无法加载。";
        const retry = document.createElement("button");
        retry.type = "button";
        retry.className = "text-link";
        retry.textContent = "重新加载";
        retry.addEventListener("click", loadExamples, { once: true });
        status.append(retry);
      }
    }
    loadExamples();

    const phases = Array.from(document.querySelectorAll("[data-phase]"));
    const route = document.querySelector(".process-rail path");
    let drawRoute;
    phases.forEach((button, i) => button.addEventListener("click", () => {
      phases.forEach((item, j) => {
        item.setAttribute("aria-pressed", String(j === i));
        document.getElementById(item.getAttribute("aria-controls")).hidden = i !== j;
      });
      if (motion && DrawSVGPlugin) {
        drawRoute?.kill();
        drawRoute = gsap.fromTo(route, { drawSVG: "0%" }, { drawSVG: "100%", duration: 0.65, ease: "power2.out" });
      }
      if (motion) gsap.fromTo(".phase-detail p:not([hidden])", { y: 6, opacity: 0.35 }, {
        y: 0, opacity: 1, duration: 0.35, overwrite: true, clearProps: "opacity,transform",
      });
    }));

    if (!gsap) return;
    gsap.registerPlugin(...[ScrollTrigger, DrawSVGPlugin].filter(Boolean));
    const media = gsap.matchMedia();
    media.add("(prefers-reduced-motion: no-preference)", () => {
      motion = true;
      if (selected()) {
        buildPlayback();
        chooseCut(currentCut, false);
      }
      deck.classList.add("is-animated");
      const intro = gsap.timeline({ defaults: { ease: "power3.out", clearProps: "transform,opacity" } });
      intro.from(".nav-shell", { y: -10, opacity: 0.45, duration: 0.48 }, 0)
        .from(".hero-visual picture", { y: 22, rotation: -10, scale: 0.88, opacity: 0.4, duration: 1.05 }, 0)
        .from(".kicker, .hero-title-art, .hero-lede", { y: 16, opacity: 0.35, duration: 0.65, stagger: 0.06 }, 0.04)
        .from(".analysis-studio", { y: 18, duration: 0.66 }, 0.12);

      const spread = gsap.timeline(ScrollTrigger ? {
        scrollTrigger: { trigger: deck, start: "top 92%", end: "bottom top", once: true },
      } : {});
      for (const reel of reels) {
        const slot = reel.dataset.slot;
        spread.fromTo(reel, { xPercent: 0, yPercent: 6, rotation: 0, scale: 0.84, opacity: 0.82 },
          { ...position[slot], opacity: 1, duration: 1.1, ease: "expo.out" }, slot === "active" ? 0 : 0.12);
      }
      if (ScrollTrigger) {
        gsap.from(".preview-shortcut path", {
          scaleY: .25, duration: .65, delay: .25, transformOrigin: "center", clearProps: "transform",
        });
        gsap.to(".hero-visual img", {
          rotation: 9, yPercent: 12, ease: "none",
          scrollTrigger: { trigger: ".hero-copy", start: "top 10%", end: "bottom top", scrub: 0.5 },
        });
        gsap.fromTo(".reel-shift", { yPercent: 3 }, {
          yPercent: -4, ease: "none",
          scrollTrigger: { trigger: deck, start: "top bottom", end: "bottom top", scrub: 0.5 },
        });
        gsap.from(".process-steps button", {
          y: 14, stagger: 0.08, duration: 0.55, clearProps: "transform",
          scrollTrigger: { trigger: ".process-steps", start: "top 94%", end: "bottom top", once: true },
        });
        if (DrawSVGPlugin) drawRoute = gsap.fromTo(route, { drawSVG: "0%" }, {
          drawSVG: "100%", duration: 0.95, ease: "power2.inOut",
          scrollTrigger: { trigger: ".process-steps", start: "top 90%", end: "bottom top", once: true },
        });
      }
      return () => {
        motion = false;
        setPlaying(false);
        drawRoute?.kill();
        route.removeAttribute("style");
        deck.classList.remove("is-animated");
        gsap.killTweensOf([...reels, rail, ...chapter.querySelectorAll(".cut-heading, .cut-details > div")]);
        reels.forEach((reel) => reel.removeAttribute("style"));
        if (selected()) {
          buildPlayback();
          chooseCut(currentCut, false);
        }
      };
    });
    media.add("(prefers-reduced-motion: no-preference) and (hover: hover) and (pointer: fine)", () => {
      const orbit = document.querySelector(".hero-visual");
      const moveOrbit = gsap.quickTo(orbit, "rotation", { duration: 0.7, ease: "power3.out" });
      function tilt(event) {
        const bounds = orbit.getBoundingClientRect();
        moveOrbit(((event.clientX - bounds.left) / bounds.width - 0.5) * 12);
      }
      const center = () => moveOrbit(0);
      orbit.addEventListener("pointermove", tilt);
      orbit.addEventListener("pointerleave", center);
      const stack = root.querySelector(".reel-stack");
      const shift = (prop) => gsap.quickTo(stack, prop, { duration: 0.65, ease: "power3.out" });
      const x = shift("x");
      const y = shift("y");
      function move(event) {
        const rect = deck.getBoundingClientRect();
        x(((event.clientX - rect.left) / rect.width - 0.5) * 18);
        y(((event.clientY - rect.top) / rect.height - 0.5) * 13);
      }
      function reset() { x(0); y(0); }
      deck.addEventListener("pointermove", move);
      deck.addEventListener("pointerleave", reset);
      return () => {
        orbit.removeEventListener("pointermove", tilt);
        orbit.removeEventListener("pointerleave", center);
        deck.removeEventListener("pointermove", move);
        deck.removeEventListener("pointerleave", reset);
      };
    });
    // Changes to results and product options move the chapters below the fold.
    if (ScrollTrigger && window.ResizeObserver) {
      const observer = new ResizeObserver(refresh);
      observer.observe(document.getElementById("results-zone"));
      observer.observe(document.querySelector(".hero"));
    }
  }

  window.ViralXShowcase = { mount, parseScript, references };
})();
