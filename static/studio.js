(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const video = $("video"), scrub = $("scrub");
  const {parseScript, references} = window.ViralXShowcase;
  const scriptsURL = document.currentScript.dataset.samples;
  const requested = new URLSearchParams(location.search).get("clip");
  let referenceKey = Object.hasOwn(references, requested) ? requested : "light";
  let scripts;
  // These swaps change the target product only. All observations and timings
  // come from the same nine groups that drive the homepage and its export.
  const portable = [
    ["一手托灯，一手贴近磁吸充电触点，合上的瞬间停半拍。", "磁吸充电"],
    ["双手各举一盏亮灯，手腕同时向下转，交代灯面与底座的相对位置。", "灯体可取下"],
    ["沿墙斜拍，从远到近连续两次把灯装回底座，第二次把手移开，露出连接处。", "对准底座"],
    ["贴着画框侧拍，手取下灯体再对准底座，拍清分离与靠近的过程。", "单手取下"],
    ["固定沙发正面机位，拍下手操作灯体开关和光斑出现的先后顺序。", "亮灯"],
    ["退到能看到整张沙发的位置，移走手，让两幅画和灯体保持在画面中心。", "客厅日景"],
    ["改到餐桌旁拍另一组挂画，保持相同安装高度，让观众认出同款灯。", "餐桌旁"],
    ["在同一组画前降低环境光，从侧边推近，拍清灯下的亮区和画框边缘。", "夜里的光"],
    ["回到客厅夜景，沙发和两幅画同时入镜。结尾定住，让视线落在两处光斑上。", "便携照画灯 · 磁吸充电"],
  ];
  const customBlocking = [
    "手持产品靠近镜头，用另一只手指明关键部位，背景留出使用场景。",
    "保持主体在画面中央，转动产品或绕拍半圈，让正面和侧面依次入镜。",
    "从侧面拍产品就位，再切近景拍第二次操作，保持手的运动方向一致。",
    "沿产品边缘切入特写，把手指与接触位置一起拍清。",
    "用手部操作带出使用前后的变化，让操作位置和结果同时入镜。",
    "手离开画面，拉回环境全景，展示使用结果和周围物件的比例。",
    "换一个真实使用位置，沿用上一镜的主体大小，带入新的环境参照。",
    "沿用相近的构图，换到第二种使用条件，靠近拍出结果的差别。",
    "回到首次展示效果的机位，稳定展示产品与环境的全貌，收在最终效果。",
  ];
  async function readReference(key) {
    if (!scripts) {
      const response = await fetch(scriptsURL);
      if (!response.ok) throw new Error("分镜加载失败，请刷新页面重试。");
      scripts = await response.json();
    }
    const {shots} = parseScript(scripts[key]);
    if (!shots.length) throw new Error("未找到原片分镜，请刷新页面重试。");
    // Recover the exact frame boundary from the millisecond label.
    const fps = key === "keys" ? 29.97 : 30;
    return shots.map(({start, end, title, fields}) => ({
      start: Math.round(start * fps) / fps, end, label:title,
      detail:fields["原片参考"].replace(/\s*\[VIDEO:[^\]]+\]/g, ""),
      action:fields["机位与动作"], caption:fields["屏幕字幕"], edit:fields["剪辑要点"], voice:fields["口播"],
    }));
  }
  const presets = [
    ["黄铜照画灯", "有线供电，暖白光", "充电，无线"],
    ["便携照画灯", "磁吸充电，可取下", "有线，插座"],
  ];
  let shots = [], active = -1, total = Number(scrub.max), importedURL = "", manual = true;
  let busy = false, selectedPreset = 0, lastFrame = 0;

  const two = value => String(value).padStart(2, "0");
  const time = value => {
    const ms = Math.round(1000 * Math.max(value, 0));
    return two(Math.floor(ms / 60000)) + ":" + two(Math.floor(ms / 1000) % 60) + "." + String(ms % 1000).padStart(3, "0");
  };
  const range = i => time(shots[i].start) + " – " + time(shots[i + 1]?.start ?? total);
  const el = (tag, cls, text = "") => {
    const item = document.createElement(tag);
    item.className = cls;
    item.textContent = text;
    return item;
  };
  function notice(message = "") {
    $("notice").textContent = message;
    $("notice").hidden = !message;
  }
  function waitFor(media, event, start) {
    return new Promise((resolve, reject) => {
      const fail = () => finish(new Error("当前浏览器无法读取这段视频，请换用 H.264 编码的 MP4。"));
      const ok = () => finish();
      const timer = setTimeout(fail, 12000);
      function finish(error) {
        clearTimeout(timer);
        media.removeEventListener(event, ok);
        media.removeEventListener("error", fail);
        error ? reject(error) : resolve();
      }
      media.addEventListener(event, ok);
      media.addEventListener("error", fail);
      start();
    });
  }
  async function seek(media, t) {
    t = Math.max(0, Math.min(t, media.duration - 0.001));
    if (Math.abs(media.currentTime - t) < 0.0001 && media.readyState >= 2) return;
    await waitFor(media, "seeked", () => { media.currentTime = t; });
  }
  function sampler(media, width, height) {
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d", {willReadFrequently:true});
    return async (at, thumb = false) => {
      await seek(media, at);
      ctx.drawImage(media, 0, 0, width, height);
      if (thumb) return canvas.toDataURL("image/jpeg", 0.85);
      return ctx.getImageData(0, 0, width, height).data;
    };
  }
  function difference(a, b) {
    let delta = 0;
    for (let i = 0; i < a.length; i += 4) {
      delta += Math.abs(a[i] - b[i]) + Math.abs(a[i+1] - b[i+1]) + Math.abs(a[i+2] - b[i+2]);
    }
    return delta * 4 / (a.length * 3);
  }
  const median = values => [...values].sort((a,b) => a-b)[Math.floor(values.length / 2)] || 0;

  // Compare adjacent downscaled RGB frames. Refine the largest transitions
  // against their two neighbors. Motion and exposure can also cause peaks.
  async function scan(media) {
    const read = sampler(media, 32, 32);
    const duration = media.duration, n = Math.min(180, Math.ceil(duration * 8));
    const changes = [];
    let previous = await read(0);
    for (let i = 1; i < n; i++) {
      const at = i * duration / n, pixels = await read(at);
      changes.push({at, score:difference(previous, pixels), previous, pixels});
      previous = pixels;
      if (i % 4 === 1) notice("正在本机计算画面差异　" + i + " / " + n);
    }
    const center = median(changes.map(c => c.score));
    const threshold = Math.max(12, center * 2.2, center + 4 * median(changes.map(c => Math.abs(c.score - center))));
    const cuts = [], gap = Math.max(.32, duration / 28);
    for (const peak of [...changes].sort((a,b) => b.score - a.score)) {
      if (peak.score < threshold || cuts.length >= 11) break;
      let lo = peak.at - duration / n, hi = peak.at;
      for (let pass = 0; pass < 6 && hi - lo > 0.01; pass++) {
        const mid = (lo + hi) / 2, pixels = await read(mid);
        if (difference(pixels, peak.previous) < difference(pixels, peak.pixels)) lo = mid;
        else hi = mid;
      }
      if (hi < gap || duration - hi < gap || cuts.some(c => Math.abs(c.start - hi) < gap)) continue;
      cuts.push({start:hi, score:peak.score});
    }
    cuts.sort((a,b) => a.start - b.start);
    const rows = [{start:0, label:"开场", detail:"记录原始构图，核对主体首次出现的位置。"}];
    for (const cut of cuts) {
      rows.push({start:cut.start, label:"画面变化 " + two(rows.length),
        detail:"相邻采样帧的平均色值相差 " + cut.score.toFixed(1) + " / 255，点击核对切镜、动作或光线变化。"});
    }
    // A continuous take can still contain a useful pause. Label motion
    // boundaries separately and never describe them as camera edits.
    if (!cuts.length && changes.length > 6) {
      const states = changes.map(c => c.score > 7 ? 1 : c.score < 4 ? -1 : 0);
      const run = Math.max(2, Math.ceil(.32 * n / duration));
      let state = 0;
      for (let i = 0; i <= states.length - run && rows.length < 12; i++) {
        if (!states[i] || states[i] === state || !states.slice(i, i+run).every(v => v === states[i])) continue;
        const start = changes[i].at;
        if (state && start > rows.at(-1).start + gap && duration - start >= gap) {
          rows.push({start, label:states[i] === 1 ? "画面变化加快" : "画面趋于平稳",
            detail:"连续采样的变化幅度发生转折，检查主体动作或镜头运动。"});
        }
        state = states[i];
      }
    }
    return {rows, n, motion: !cuts.length && rows.length > 1};
  }

  async function openClip({file, auto = false, reset = false, key = referenceKey} = {}) {
    if (busy) return;
    if (file && file.size > 200 * 1024 * 1024) return notice("视频超过 200 MB，请先截取一段。");
    busy = true;
    for (const id of ["reference","detect","import","reset","next","scriptTab"]) $(id).disabled = true;
    video.pause();
    const reader = document.createElement("video");
    reader.muted = reader.playsInline = true;
    reader.preload = "auto";
    const ref = references[key];
    const base = "/static/assets/tiktok-" + ref.id;
    const url = file ? URL.createObjectURL(file) : reset ? base + ".mp4" : importedURL || base + ".mp4";
    try {
      let rows, n, motion;
      if (auto) {
        notice("正在读取视频，文件留在你的设备上。");
        await waitFor(reader, "loadeddata", () => { reader.src = url; reader.load(); });
        if (!Number.isFinite(reader.duration) || reader.duration < .15 || !reader.videoWidth) throw new Error("无法确定视频时长或画面尺寸。");
        if (reader.duration > 180.001) throw new Error("请导入不超过 3 分钟的视频片段。");
        ({rows,n,motion} = await scan(reader));
        const capture = sampler(reader, Math.min(480, Math.max(1, Math.round(192 * reader.videoWidth / reader.videoHeight))), 192);
        for (let i = 0; i < rows.length; i++) {
          const delta = (rows[i+1]?.start ?? reader.duration) - rows[i].start;
          rows[i].thumb = await capture(rows[i].start + Math.min(.12, delta / 3), true);
        }
      } else {
        rows = await readReference(key);
      }
      if (file || reset) {
        const old = importedURL;
        referenceKey = key;
        importedURL = file ? url : "";
        video.poster = file ? rows[0].thumb : base + ".webp";
        video.preload = "auto";
        video.src = url;
        video.load();
        if (old) URL.revokeObjectURL(old);
        $("title").textContent = file ? file.name.replace(/\.[^.]+$/, "") || "本地视频" : ref.title;
        $("original").href = "https://www.tiktok.com/@" + ref.author + "/video/" + ref.id;
        $("original").textContent = "@" + ref.author + " ↗";
        $("original").setAttribute("aria-label","在 TikTok 查看 @" + ref.author + " 的原帖");
        $("rate").textContent = "1×";
        video.muted = true;
        soundIcon();
        $("presets").hidden = Boolean(file) || key !== "light";
        setPreset(file ? -1 : ref.product ? 2 : 0);
      } else if (auto) video.currentTime = 0;
      manual = !auto;
      shots = rows;
      total = auto ? reader.duration : rows.at(-1).end;
      scrub.max = total;
      $("duration").textContent = time(total);
      $("source").textContent = importedURL ? "本地视频" : "TikTok 原片";
      $("original").hidden = Boolean(importedURL);
      $("details").textContent = (importedURL ? reader.videoWidth + " × " + reader.videoHeight : "9:16") + "　·　" + total.toFixed(2) + " 秒";
      $("reset").lastChild.textContent = importedURL ? "返回 TikTok 原片" : "还原原片分镜";
      $("reset").hidden = !auto;
      $("detect").hidden = auto;
      $("count").textContent = two(rows.length);
      $("foot").textContent = auto ? "按画面差异估算，切点需人工核对" : "分镜按动作分组，时间码对应原片位置";
      if (auto) {
        $("insight").textContent = rows.length > 1 ? "检测到 " + (rows.length - 1) + " 处明显画面变化" : "未检测到明显切点，保留为一个长镜头";
        $("reason").textContent = "本机抽取 " + n + " 帧比较颜色变化。以下是候选分段，快速运动或亮度变化也可能触发切点。";
        if (motion) {
          $("insight").textContent = "长镜头里有 " + (rows.length - 1) + " 处节奏变化";
          $("reason").textContent = "本机比较了 " + n + " 帧，未发现明确切镜。按画面的动静变化分段，可拖动进度条再调整。";
        }
        $("note").textContent = "仅测画面变化，未识别物体或声音。";
      } else {
        $("insight").textContent = ref.insight;
        $("reason").textContent = ref.reason;
        $("note").textContent = "按动作分成 " + rows.length + " 组，点击分镜回看原片。";
      }
      showTab(false);
      invalidate();
      render();
      $("shots").scrollTop = 0;
      notice();
    } catch (error) {
      if (file && importedURL !== url) URL.revokeObjectURL(url);
      notice(error.message || "无法读取视频。");
    } finally {
      reader.removeAttribute("src");
      reader.load();
      busy = false;
      $("reference").value = referenceKey;
      for (const id of ["reference","detect","import","reset","next","scriptTab"]) $(id).disabled = false;
    }
  }
  function render() {
    active = -1;
    $("count").textContent = two(shots.length);
    $("marks").replaceChildren();
    $("shots").replaceChildren();
    shots.forEach((shot, i) => {
      const row = el("button","row"), text = el("div",""), image = el(shot.thumb ? "img" : "span","preview");
      const mark = el("span","");
      mark.style.flexGrow = (shots[i+1]?.start ?? total) - shot.start;
      $("marks").append(mark);
      const heading = el("h3","",shot.label);
      heading.append(el("span","stamp", range(i)));
      text.append(heading, el("p","",shot.detail));
      if (shot.thumb) {
        image.src = shot.thumb;
        image.alt = "";
      } else {
        image.style.backgroundImage = "url('/static/assets/tiktok-" + references[referenceKey].id + "-shots.webp')";
        image.style.backgroundSize = (shots.length * 100) + "% auto";
        image.style.backgroundPosition = (i * 100 / Math.max(1, shots.length - 1)) + "% 50%";
      }
      const icon = $("playback").firstElementChild.cloneNode(true);
      icon.querySelector("use").setAttribute("href", "#play");
      row.append(el("span","number",two(i+1)), image, text, icon);
      row.addEventListener("click", () => {
        video.pause();
        // Enter the frame rather than landing just before a rounded PTS.
        video.currentTime = Math.min(total, shot.start + (manual ? 0.00001 : 0));
        sync();
        const player = document.querySelector(".player");
        if (innerWidth <= 900) {
          const list = $("shots");
          const offset = row.getBoundingClientRect().top - list.getBoundingClientRect().top;
          if (player.getBoundingClientRect().top < 0 || row.getBoundingClientRect().bottom > innerHeight) {
            player.scrollIntoView({block:"start", behavior:"smooth"});
          }
          list.scrollBy({top:offset - (list.clientHeight - row.offsetHeight) / 2, behavior:"smooth"});
        }
      });
      $("shots").append(row);
    });
    sync();
  }
  function sync() {
    const at = video.currentTime;
    let index = 0;
    $("time").textContent = time(at);
    scrub.value = at;
    shots.forEach((shot, i) => {
      if (at + 1e-5 >= shot.start) index = i;
      const length = (shots[i+1]?.start ?? total) - shot.start;
      $("marks").children[i].style.setProperty("--p", Math.max(0, Math.min(100, 100 * (at - shot.start) / length)) + "%");
    });
    if (index !== active && shots.length) {
      active = index;
      $("merge").hidden = manual || index === 0;
      $("shotmark").textContent = two(index+1) + " / " + two(shots.length);
      [...$("shots").children].forEach((item,i) => item.setAttribute("aria-current", String(i === index)));
      const list = $("shots"), current = list.children[index];
      if (!video.paused && list.scrollHeight > list.clientHeight) {
        const offset = current.getBoundingClientRect().top - list.getBoundingClientRect().top;
        if (offset < 0 || offset + current.offsetHeight > list.clientHeight) {
          list.scrollBy({top:offset - list.clientHeight / 3, behavior:"smooth"});
        }
      }
    }
  }
  function playState() {
    const playing = !video.paused && !video.ended;
    document.body.classList.toggle("playing", playing);
    $("playback").querySelector("use").setAttribute("href", playing ? "#pause" : "#play");
    $("playback").setAttribute("aria-label", playing ? "暂停" : "播放");
    $("toggle").setAttribute("aria-label", playing ? "暂停原片" : "播放原片");
    cancelAnimationFrame(lastFrame);
    function tick() {
      sync();
      if (!video.paused) lastFrame = requestAnimationFrame(tick);
    }
    tick();
  }
  function soundIcon() {
    $("mute").querySelector("use").setAttribute("href", video.muted ? "#silent" : "#sound");
    $("mute").setAttribute("aria-label",video.muted ? "打开声音" : "静音");
  }
  function toggle() {
    if (!video.paused) video.pause();
    else video.play().catch(error => {
      if (error.name !== "AbortError") showMediaError();
    });
  }
  function showMediaError() {
    notice(importedURL ? "无法播放此视频，请试用 H.264 编码的 MP4。" : "原片暂时无法播放。点击上方作者名可以查看 TikTok 原帖。");
  }
  video.onerror = showMediaError;
  $("toggle").onclick = $("playback").onclick = toggle;
  video.onplay = video.onpause = video.onended = playState;
  video.onseeked = video.ontimeupdate = sync;
  scrub.oninput = () => {video.currentTime = Number(scrub.value); sync();};
  $("mute").onclick = () => {video.muted = !video.muted; soundIcon();};
  $("rate").onclick = () => {
    const rates = [1,1.5,2,0.5];
    video.playbackRate = rates[(rates.indexOf(video.playbackRate)+1) % rates.length];
    $("rate").textContent = video.playbackRate + "×";
  };
  $("expand").onclick = async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else if ($("expand").requestFullscreen) await document.querySelector(".player").requestFullscreen();
      else video.webkitEnterFullscreen();
    } catch { notice("当前浏览器暂不支持全屏。"); }
  };
  $("import").onclick = () => $("upload").click();
  $("upload").onchange = () => {
    const file = $("upload").files[0];
    if (file) openClip({file, auto:true});
    $("upload").value = "";
  };
  $("reference").onchange = async () => {
    await openClip({reset:true, key:$("reference").value});
    const url = new URL(location.href);
    url.searchParams.set("clip", referenceKey);
    history.replaceState(null, "", url);
  };
  $("reset").onclick = () => openClip({reset:true});
  $("detect").onclick = () => openClip({auto:true});
  function updateSegments() {
    $("insight").textContent = "已调整为 " + shots.length + " 段";
    $("reason").textContent = "拖动时间轴，在想要的位置分段。选中任一后续片段，可以把它和前一段合并。";
    notice();
    invalidate();
    render();
  }
  $("split").onclick = async () => {
    if (busy || manual) return;
    video.pause();
    if (video.readyState < 2 || video.seeking) return notice("画面正在定位，请稍后再分段。");
    const start = video.currentTime;
    if (shots.length >= 24) return notice("每条视频最多可划分 24 段。");
    if (total - start < .1 || shots.some(shot => Math.abs(shot.start - start) < .1))
      return notice("请将播放头移到距离分段边界至少 0.1 秒的位置。");
    const original = shots;
    const thumb = await sampler(video, Math.min(480, Math.round(192*video.videoWidth/video.videoHeight)), 192)(start, true);
    if (original !== shots || busy) return;
    shots.push({start, label:"手动分段", detail:"按播放头位置标记，脚本将采用这段时长。", thumb});
    shots.sort((a,b) => a.start - b.start);
    updateSegments();
  };
  $("merge").onclick = () => {
    if (busy || manual || active < 1) return;
    video.pause();
    shots.splice(active, 1);
    updateSegments();
  };
  function showTab(script) {
    $("analysis").hidden = script;
    $("script").hidden = !script;
    $("detect").hidden = script || !manual;
    $("split").hidden = script || manual;
    $("analysisTab").setAttribute("aria-pressed", String(!script));
    $("scriptTab").setAttribute("aria-pressed", String(script));
  }
  $("analysisTab").onclick = () => showTab(false);
  $("scriptTab").onclick = $("next").onclick = () => {
    showTab(true);
    if (selectedPreset >= 0 && $("result").hidden) generate();
    if (innerWidth <= 900) document.querySelector(".tabs").scrollIntoView({block:"start", behavior:"smooth"});
  };
  function feedback(text, error = false) {
    $("feedback").textContent = text;
    $("feedback").classList.toggle("error", error);
  }
  function invalidate() {
    $("result").hidden = true;
    $("empty").hidden = false;
    $("draft").value = "";
    feedback("本机按镜头结构和卖点编排，未调用云端模型。");
  }
  function selectPreset(i) {
    selectedPreset = i;
    document.querySelectorAll("[data-preset]").forEach(b => b.setAttribute("aria-pressed", String(Number(b.dataset.preset) === i)));
  }
  function setPreset(i) {
    selectPreset(i);
    [$("product").value, $("fact").value, $("exclude").value] = i === 2 ? references[referenceKey].product : presets[i] || ["","",""];
    invalidate();
  }
  document.querySelectorAll("[data-preset]").forEach(button => {
    button.onclick = () => {setPreset(Number(button.dataset.preset)); generate();};
  });
  $("brief").oninput = () => {selectPreset(-1); invalidate();};
  function readBrief() {
    const forbidden = $("exclude").value.split(/[,，、;；\n]+/);
    const features = [];
    for (const part of $("fact").value.split(/[，,、；;。\n]+/)) {
      const value = part.trim();
      if (!value) continue;
      const negative = value.match(/^(?:禁止|严禁|不得|不许|不要|不能|禁用|不支持|不包含|不具备)(?:宣传|宣称|提及|描述|使用|出现|写成|写|说|标注)?\s*[：:]?\s*(.+)$/);
      if (negative) forbidden.push(negative[1]);
      else features.push(value);
    }
    return {features, forbidden:forbidden.map(v => v.trim().toLowerCase()).filter(Boolean)};
  }
  function generate() {
    const name = $("product").value.trim();
    if (!name || !$("fact").value.trim() || !shots.length) return feedback("请填写产品名称和已确认的卖点。", true);
    const {features, forbidden} = readBrief();
    const fact = features.join("，");
    if (!features.length) return feedback("请填写可以拍出来的产品卖点。", true);
    const first = features[0], last = features.at(-1);
    const instructions = [
      "固定全景，保留产品使用前的环境，给观众留下可对照的参照物。",
      "切到细节，靠近" + name + "，用特写呈现「" + first + "」。",
      "换侧面机位，实际演示「" + last + "」，让变化发生在镜头内。",
      "拉回首镜机位，锁定曝光和构图，留出一秒展示使用后的效果。",
    ];
    const plan = ["# " + name + " · " + total.toFixed(2) + " 秒拍摄脚本", "目标产品　" + fact];
    if (!importedURL) plan.push("TikTok 原片　" + $("original").href);
    plan.push(manual ? "沿用原片 9 组动作的顺序和时长。拍摄动作与字幕按目标产品改写，功能以自己的实物为准。"
      : "分段来自本地画面差异检测。以下动作为拍摄建议，切点待核对。");
    shots.forEach((shot,i) => {
      if (manual) {
        const preset = selectedPreset >= 0;
        const [action, caption] = selectedPreset === 1 ? portable[i] : preset ?
          [shot.action, shot.caption] : [customBlocking[i], i === 0 || i === shots.length - 1 ? name : features[(i-1) % features.length]];
        const edit = preset ? "\n剪辑　" + shot.edit : "";
        const voice = selectedPreset === 2 && shot.voice ? "\n口播　" + shot.voice : "";
        plan.push("## " + two(i+1) + "　" + range(i) + "\n原片　" + shot.detail +
          "\n实拍　" + action + voice + "\n字幕　" + caption + edit);
        return;
      }
      const phase = shots.length === 1 ? 0 : Math.round(3*i/(shots.length-1));
      let action = instructions[phase];
      if (shots.length === 1) action = "固定机位，先留出环境，再在同一镜头演示「" + fact + "」，最后停在产品全貌。";
      else if (shots.length === 2 && i === 1) action = "切到产品实拍，演示「" + fact + "」，定格使用后的画面。";
      else if (shots.length > 4 && i > 0 && i < shots.length-1)
        action = ["侧面跟拍操作过程","近拍关键部位","切回使用者视角","停在结果细节"][(i-1)%4] + "，展示「" + features[(i-1)%features.length] + "」。";
      const line = i === 0 ? name : i === shots.length-1 ? name + " · " + last : features[(i-1)%features.length];
      plan.push("## " + two(i+1) + "　" + range(i) + "\n" + action + "\n字幕建议　" + line);
    });
    const draft = plan.join("\n\n");
    if (forbidden.some(word => draft.toLowerCase().includes(word)))
      return feedback("脚本与禁用词冲突，请调整卖点、名称或禁用词后重新生成。",true);
    $("draft").value = draft;
    $("result").hidden = false;
    $("draft").scrollTop = 0;
    $("empty").hidden = true;
    feedback("已按 " + shots.length + " 段时间轴在本机编排，未调用云端模型。");
  }
  $("brief").onsubmit = e => {e.preventDefault(); generate();};
  function canExport() {
    const value = $("draft").value.trim().toLowerCase();
    if (!value || readBrief().forbidden.some(word => value.includes(word))) {
      feedback("请先补全脚本并移除禁用词。",true);
      return false;
    }
    return true;
  }
  $("copy").onclick = async () => {
    if (!canExport()) return;
    try {await navigator.clipboard.writeText($("draft").value); feedback("脚本已复制，可以粘贴到 LibTV。");}
    catch { $("draft").select(); feedback("已选中全部内容，请使用系统复制快捷键。"); }
  };
  $("save").onclick = () => {
    if (!canExport()) return;
    const a = el("a","");
    a.href = URL.createObjectURL(new Blob([$("draft").value], {type:"text/markdown;charset=utf-8"}));
    a.download = "ViralX-" + $("product").value.trim().replace(/[\\/:*?"<>|]/g,"_") + ".md";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 10000);
    feedback("脚本已导出为 Markdown。");
  };
  openClip({reset:true});
  if (video.error) showMediaError();
})();
