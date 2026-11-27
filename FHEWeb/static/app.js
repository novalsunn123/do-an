"use strict";
const $ = (id) => document.getElementById(id);
const BLOCKS = [["Initial", "Lớp đầu"], ["Layer 1", "Layer 1"], ["Layer 2", "Layer 2"], ["Layer 3", "Layer 3"], ["Final", "Lớp cuối"]];
const CLASS_NAMES = { Handgun: "HANDGUN (Súng)", Knife: "KNIFE (Dao)" };
const CARDS = ["gatebar", "card-keys", "card-encrypt", "card-infer", "card-result", "card-decrypt", "card-plain", "card-summary", "card-failed", "queuecard"];
const SPLIT_NAMES = { bootstrap: "Bootstrap", convolution: "Tích chập", activation: "ReLU", downsample: "Chuyển stage", key_load: "Nạp khóa và dữ liệu tiền tính" };

const fmt = (x, d = 1) => Number(x).toFixed(d).replace(".", ",");
const signed = (x, d = 3) => (x >= 0 ? "+" : "−") + fmt(Math.abs(x), d);
const clock = (s) => { s = Math.max(0, Math.round(s)); return String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0"); };
const int = (n) => Number(n).toLocaleString("vi-VN");
const mib = (b) => fmt(b / 1048576, 1) + " MiB";
const size = (b) => (b >= 1073741824 ? fmt(b / 1073741824, 2) + " GiB" : b >= 1048576 ? fmt(b / 1048576, 1) + " MiB" : fmt(b / 1024, 1) + " KiB");
const minutes = (s) => (s < 90 ? "dưới 2 phút" : "khoảng " + Math.round(s / 60) + " phút");
const store = {
  get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
  set(k, v) { try { v === null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch (e) { /* private window */ } },
};

let selection = null;
let jobId = null, source = null, lastSeq = -1, runName = null;
let state = null;

function freshState() { return { blocksDone: {}, currentBlock: "", trace: [], filter: "all", keysDone: false }; }

// ------------------------------------------------------------------ helpers

function row(table, cells, tag = "td", classes = []) {
  const tr = document.createElement("tr");
  cells.forEach((c, k) => { const x = document.createElement(tag); x.textContent = c; if (classes[k]) x.className = classes[k]; tr.append(x); });
  table.append(tr); return tr;
}

function logLine(step, text) {
  const box = $("log-" + step); if (!box) return;
  const near = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
  box.append(text + "\n"); if (near) box.scrollTop = box.scrollHeight;
}

function setFlow(step, cls) { const li = document.querySelector(`#flow li[data-step=${step}]`); if (li) li.className = cls; }

function clearViews() {
  for (const id of ["log", "log-keys", "log-encrypt", "log-decrypt"]) $(id).textContent = "";
  for (const id of ["blocks", "params", "keyfiles", "encsample", "ressample", "summary", "compare"]) $(id).replaceChildren();
  for (const id of ["dl-input", "dl-result", "runlinks"]) $(id).hidden = true;
  for (const id of ["encstructure", "pairnote", "resnote", "resources", "keysummary", "summarylinks"]) $(id).textContent = "";
  $("verdict").hidden = true; $("keyprogress").hidden = true;
  document.querySelectorAll(".filters button").forEach((b) => b.classList.toggle("on", b.dataset.kind === "all"));
}

function sampleTable(table, c) {
  table.replaceChildren(); row(table, ["Đa thức", "Lớp", "Các hệ số đầu tiên (thập phân)"], "th");
  for (const s of c.sample) row(table, [s.poly, `${s.bits} bit`, s.values.map(int).join("  ")], "td", ["", "", "hexline"]);
}

function describeCipher(c) {
  return `${c.polynomials} đa thức × ${c.limbs} lớp × ${int(c.coefficients_per_limb)} hệ số = ${int(c.coefficients_total)} số 64 bit ` +
    `(${size(c.coefficient_bytes)}), cộng ${int(c.other_bytes)} byte đầu tệp. Tổng ${int(c.bytes)} byte.`;
}

// ------------------------------------------------------------------ machine status

async function refreshMachine() {
  const box = $("machine");
  try {
    const s = await (await fetch("/api/status")).json();
    let text, cls = "machine";
    if (s.problem) { text = "Máy chưa sẵn sàng: " + s.problem; cls += " bad"; }
    else if (s.blocked) { text = "Máy đang bận: " + s.blocked; cls += " busy"; }
    else if (s.busy) { text = `Đang có một ảnh được xử lý · hàng đợi: ${s.queue}/${s.max_waiting}`; cls += " busy"; }
    else text = `Máy rảnh · hàng đợi: ${s.queue}/${s.max_waiting}`;
    box.textContent = `${text} · RAM trống ${fmt(s.free_gib, 0)} GiB · ${s.threads} luồng`;
    box.className = cls;
  } catch (e) { box.textContent = "Không kết nối được tới máy chủ."; box.className = "machine bad"; }
}

// ------------------------------------------------------------------ choosing an image

function showError(message) { const e = $("inputerror"); e.hidden = !message; e.textContent = message || ""; }

function chooseFile(file) {
  showError(""); selection = null; $("start").disabled = true;
  if (!file) return;
  if (file.size > 2 * 1024 * 1024) { showError("Ảnh lớn hơn 2 MB."); return; }
  const url = URL.createObjectURL(file), img = new Image();
  img.onload = () => {
    if (img.naturalWidth !== 32 || img.naturalHeight !== 32) {
      showError(`Ảnh phải đúng 32×32 điểm ảnh, ảnh của bạn là ${img.naturalWidth}×${img.naturalHeight}.`); $("previewbox").hidden = true; return;
    }
    selection = { file }; $("preview").src = url; $("previewbox").hidden = false;
    $("previewinfo").textContent = "Ảnh 32×32 RGB đúng như bạn tải lên (3072 giá trị)"; $("start").disabled = false;
  };
  img.onerror = () => showError("Tệp không phải ảnh hợp lệ. Chỉ nhận PNG, JPEG, BMP hoặc WebP.");
  img.src = url;
}

// ------------------------------------------------------------------ starting a job

async function start() {
  if (!selection) return;
  $("start").disabled = true; showError("");
  const label = document.querySelector("input[name=label]:checked").value;
  const query = ["manual=1", label ? "label=" + label : ""].filter(Boolean).join("&");
  let response;
  try { response = await fetch("/api/jobs?" + query, { method: "POST", body: selection.file }); }
  catch (e) { showError("Không kết nối được tới máy chủ."); $("start").disabled = false; return; }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) { showError(body.error || "Máy chủ từ chối ảnh này."); $("start").disabled = false; return; }
  attach(body.id);
}

function attach(id) {
  if (source) source.close();
  jobId = id; lastSeq = -1; state = freshState(); runName = null; store.set("fhe_job", id);
  for (const c of CARDS) $(c).hidden = true;
  clearViews(); $("card-input").hidden = true; setFlow("input", "done");
  source = new EventSource(`/api/jobs/${id}/events`);
  source.onmessage = (m) => { const e = JSON.parse(m.data); if (e.seq > lastSeq) { lastSeq = e.seq; handle(e); } };
  source.onerror = () => { if (source && source.readyState === EventSource.CLOSED) source.close(); };
}

function reset() {
  if (source) source.close();
  source = null; jobId = null; store.set("fhe_job", null);
  for (const c of CARDS) $(c).hidden = true;
  $("runlinks").hidden = true; $("card-input").hidden = false; $("start").disabled = !selection;
  document.querySelectorAll("#flow li").forEach((li) => (li.className = ""));
}

// ------------------------------------------------------------------ events

function handle(e) {
  switch (e.type) {
    case "queue":
      $("queuecard").hidden = false;
      $("queuetext").textContent = `Bạn đứng thứ ${e.position} trong hàng đợi. Ước chờ ${minutes(e.wait_seconds)} (ước tính theo lần đo trước).`;
      break;
    case "blocked": $("queuecard").hidden = false; $("queuetext").textContent = "Máy đang bận: " + e.reason + ". Ảnh của bạn sẽ chạy ngay khi máy rảnh."; break;
    case "state": onState(e); break;
    case "run": runName = e.name; $("runlinks").hidden = false; $("runlink").href = `/runs/${e.name}/`; break;
    case "gate": onGate(e); break;
    case "step": onStep(e); break;
    case "trace": onTrace(e); break;
    case "log": logLine(e.step, e.text); if (e.serialized !== undefined) keyProgress(e.serialized, e.expected); break;
    case "keyfiles": renderLiveKeys(e); break;
    case "resource": $("resources").textContent = `FHEServer đang dùng ${fmt(e.rss_gib, 1)} GiB bộ nhớ · CPU khoảng ${fmt(e.cores, 1)} lõi bận`; break;
    case "result": onResult(e); break;
  }
}

function hideGate() {
  $("gatebar").hidden = true;
  document.querySelectorAll("#flow li.next").forEach((li) => li.classList.remove("next"));
}

function onGate(e) {
  $("gatebar").hidden = false;
  $("gatetitle").textContent = "Bước tiếp theo: " + e.label;
  $("gatedetail").textContent = e.detail;
  $("gatetimeout").textContent = `Nếu không bấm trong ${Math.round(e.timeout / 60)} phút, lần chạy sẽ dừng và giải phóng máy.`;
  const box = $("gateopts"); box.replaceChildren();
  for (const o of e.options) {
    const r = document.createElement("div"); r.className = "gateopt";
    const btn = document.createElement("button"); btn.className = "primary"; btn.textContent = "▶ " + o.label; btn.disabled = !!o.disabled;
    btn.onclick = () => goNext(e.next, o.value); r.append(btn);
    if (o.note) { const small = document.createElement("small"); small.textContent = o.note; r.append(small); }
    box.append(r);
  }
  const li = document.querySelector(`#flow li[data-step=${e.next}]`);
  if (li && !li.className) li.className = "next";
}

async function goNext(step, choice) {
  document.querySelectorAll("#gateopts button").forEach((b) => (b.disabled = true));
  const r = await fetch(`/api/jobs/${jobId}/next?step=${step}${choice ? "&choice=" + choice : ""}`, { method: "POST" });
  if (!r.ok) document.querySelectorAll("#gateopts button").forEach((b) => (b.disabled = false));
}

function onState(e) {
  if (["done", "failed", "cancelled"].includes(e.state)) hideGate();
  if (e.state === "running") $("queuecard").hidden = true;
  if (e.state === "queued") $("queuecard").hidden = false;
  if (e.state === "cancelled") {
    $("queuecard").hidden = true; $("card-failed").hidden = false;
    $("failtext").textContent = e.step === "queue" ? "Đã hủy khi đang chờ trong hàng đợi." : "Đã dừng ở bước: " + stepName(e.step) + ".";
    $("failmsg").hidden = true; closeSource();
  }
  if (e.state === "failed") {
    $("card-failed").hidden = false; $("failtext").textContent = "Lỗi ở bước: " + stepName(e.step) + ".";
    $("failmsg").hidden = false; $("failmsg").textContent = e.message || ""; closeSource();
    document.querySelector("#flow li.active")?.classList.add("failed");
  }
  if (e.state === "done") closeSource();
}

function closeSource() { if (source) { source.close(); source = null; } store.set("fhe_job", null); $("cancel").hidden = true; }
const stepName = (s) => ({ keys: "② khóa", encrypt: "③ mã hóa", infer: "④ server tính", decrypt: "⑥ giải mã", plain: "⑦ đối chiếu", queue: "hàng đợi" }[s] || s || "");

function keyProgress(done, expected) {
  $("keybar").style.width = Math.min(100, Math.round(done / expected * 100)) + "%";
  $("keybarinfo").textContent = `Đã ghi xong ${done} / ${expected} mục`;
}

function renderLiveKeys(e) {
  if (state.keysDone) return;
  const t = $("keyfiles"); t.replaceChildren(); row(t, ["Tệp đang được ghi", "Kích thước hiện tại"], "th");
  for (const f of e.files) row(t, [f.name, size(f.bytes)], "td", ["", "num"]);
  $("keysec").textContent = fmt(e.elapsed, 0) + " s";
}

function renderParams(params) {
  const t = $("params"); t.replaceChildren(); if (!params || !params.length) return;
  row(t, ["Đọc từ tệp trong thư mục khóa", "Nội dung"], "th");
  for (const p of params) row(t, [p.source, p.value]);
}

function onStep(e) {
  const s = e.name;
  if (e.state === "start") hideGate();
  if (s === "keys" && e.state === "start") {
    setFlow("keys", "active"); $("card-keys").hidden = false;
    $("keystag").textContent = e.new ? "ĐANG SINH KHÓA MỚI" : "BỘ KHÓA CÓ SẴN"; $("keystag").className = "tag " + (e.new ? "cipher" : "clear");
    $("keyprogress").hidden = !e.new; $("keybar").style.width = "0%"; $("keybarinfo").textContent = "Đang dựng ngữ cảnh CKKS…";
    $("keysec").textContent = e.new ? "đang sinh khóa…" : "";
    renderParams(e.parameters);
  }
  if (s === "keys" && e.state === "done") {
    setFlow("keys", "done"); state.keysDone = true; $("keyprogress").hidden = true;
    $("keystag").textContent = e.new ? "BỘ KHÓA MỚI" : "BỘ KHÓA CÓ SẴN"; $("keystag").className = "tag clear";
    if (e.new) $("keysec").textContent = fmt(e.seconds, 1) + " s";
    renderParams(e.parameters);
    const t = $("keyfiles"); t.replaceChildren(); row(t, ["Tệp", "Kích thước", "Client", "Server"], "th");
    for (const f of e.files) {
      const tr = row(t, [f.name, size(f.bytes), f.client ? "✔ có" : "✘", f.server ? "✔ có" : "✘ không"], "td", ["", "num", f.client ? "yes" : "no", f.server ? "yes" : "no"]);
      if (f.name === "secret-key.txt") tr.classList.add("secret");
    }
    $("keysummary").textContent = (e.created ? `Bộ khóa sinh lúc ${e.created}. ` : e.new ? "Bộ khóa này chỉ dùng cho lần chạy này và sẽ bị xóa khi xong. " : "") +
      `Tổng ${size(e.total_bytes)}. Khóa bí mật: client ${e.client_has_secret ? "có" : "không"}, server ${e.server_has_secret ? "CÓ (lỗi)" : "không có"}.`;
  }
  if (s === "encrypt" && e.state === "start") {
    setFlow("encrypt", "active"); $("card-encrypt").hidden = false;
    $("encplain").src = `/api/jobs/${jobId}/image`; $("encsec").textContent = "đang mã hóa…";
  }
  if (s === "encrypt" && e.state === "done") {
    setFlow("encrypt", "done"); $("encsec").textContent = fmt(e.seconds, 1) + " s";
    const c = e.cipher;
    if (c.error) $("encstructure").textContent = "Không đọc được cấu trúc tệp: " + c.error;
    else { $("encstructure").textContent = `Bản mã ${mib(e.bytes)}: ` + describeCipher(c); state.inputLimbs = c.limbs; sampleTable($("encsample"), c); }
    if (e.again) $("pairnote").textContent = `Mã hóa lại cùng ảnh bằng cùng khóa: ${int(e.again.equal)} trên ${int(e.again.total)} hệ số giống nhau, hệ số tương quan lớn nhất giữa các lớp tương ứng = ${fmt(e.again.max_abs_correlation, 4)}.`;
    if (runName) { $("dl-input").hidden = false; $("dl-input").href = `/runs/${runName}/data/input.bin`; }
  }
  if (s === "infer" && e.state === "start") {
    setFlow("infer", "active"); $("card-infer").hidden = false; $("cancel").hidden = false;
    $("c-boot").textContent = `0 / ${e.total_ops.bootstrap}`; $("c-relu").textContent = `0 / ${e.total_ops.relu}`; $("c-conv").textContent = `0 / ${e.total_ops.conv}`;
    state.total = e.total_ops; renderBlocks(); $("barinfo").textContent = "Đang nạp ngữ cảnh và khóa…";
  }
  if (s === "infer" && e.state === "done") {
    setFlow("infer", "done"); setFlow("result", "active"); $("bar").style.width = "100%"; $("infclock").textContent = fmt(e.seconds, 1) + " s";
    $("barinfo").textContent = "Xong."; $("cancel").hidden = true; $("resources").textContent = "";
    $("card-result").hidden = false;
    const c = e.result_cipher;
    $("resnote").textContent = c.error ? "Không đọc được cấu trúc tệp: " + c.error : `Bản mã ${mib(e.result_bytes)}: ` + describeCipher(c) +
      (state.inputLimbs && c.limbs < state.inputLimbs ? ` Bản mã đầu vào có ${state.inputLimbs} lớp.` : "");
    if (!c.error) sampleTable($("ressample"), c);
    if (runName) { $("dl-result").hidden = false; $("dl-result").href = `/runs/${runName}/data/result.bin`; }
  }
  if (s === "decrypt" && e.state === "start") { setFlow("result", "done"); setFlow("decrypt", "active"); $("card-decrypt").hidden = false; $("decsec").textContent = "đang giải mã…"; }
  if (s === "decrypt" && e.state === "done") {
    setFlow("decrypt", "done"); $("decsec").textContent = fmt(e.seconds, 1) + " s";
    setScore("h", e.handgun); setScore("k", e.knife);
    const v = $("verdict"); v.hidden = false; v.className = "verdict"; v.replaceChildren();
    v.append("Điểm số cao hơn thắng ⇒ DỰ ĐOÁN: " + (CLASS_NAMES[e.prediction] || e.prediction));
    if (e.correct !== null && e.correct !== undefined) {
      if (!e.correct) v.className = "verdict wrong";
      const small = document.createElement("small"); small.textContent = `Nhãn thật: ${e.true_class} ${e.correct ? "✔ ĐÚNG" : "✘ SAI"}`; v.append(small);
    }
  }
  if (s === "plain" && e.state === "start") setFlow("plain", "active");
  if (s === "plain" && e.state === "done") setFlow("plain", e.plain ? "done" : "skipped");
}

function setScore(which, value) {
  const bar = $("s-" + which), pct = Math.min(Math.abs(value) / 8, 1) * 50;
  bar.style.left = (value >= 0 ? 50 : 50 - pct) + "%"; bar.style.width = pct + "%";
  $("v-" + which).textContent = signed(value);
}

function renderBlocks() {
  const box = $("blocks"); box.replaceChildren();
  for (const [key, label] of BLOCKS) {
    const span = document.createElement("span"); const sec = state.blocksDone[key];
    span.className = sec !== undefined ? "done" : key === state.currentBlock ? "active" : "";
    span.textContent = label + (sec !== undefined ? ` ✔ ${fmt(sec, 1)} s` : key === state.currentBlock ? " ▶" : "");
    box.append(span);
  }
}

function matchesFilter(t) { return state.filter === "all" || t.kind === state.filter; }

function renderLog() {
  const box = $("log"); box.replaceChildren();
  for (const t of state.trace) {
    if (!matchesFilter(t)) continue;
    const line = document.createElement("span"); line.className = "ln k-" + t.kind; line.textContent = t.raw + "\n"; box.append(line);
  }
  box.scrollTop = box.scrollHeight;
}

function onTrace(e) {
  const t = { raw: e.raw, kind: e.kind }; state.trace.push(t);
  if (matchesFilter(t)) {
    const line = document.createElement("span"); line.className = "ln k-" + e.kind; line.textContent = e.raw + "\n";
    const log = $("log"), near = log.scrollHeight - log.scrollTop - log.clientHeight < 40; log.append(line); if (near) log.scrollTop = log.scrollHeight;
  }
  $("c-boot").textContent = `${e.bootstrap} / ${state.total.bootstrap}`;
  $("c-relu").textContent = `${e.relu} / ${state.total.relu}`;
  $("c-conv").textContent = `${e.conv} / ${state.total.conv}`;
  $("bar").style.width = Math.round(e.progress * 100) + "%";
  $("infclock").textContent = "đã chạy " + clock(e.elapsed);
  $("barinfo").textContent = `${e.done_ops} / ${e.total_ops} bước của mạch đã xong (tích chập, bootstrap, ReLU, chuyển stage)`;
  if (e.block) state.currentBlock = e.block;
  if (e.layer_done) state.blocksDone[e.layer_done] = e.seconds;
  renderBlocks();
}

function onResult(e) {
  const table = $("compare"); table.replaceChildren();
  if (e.plain) {
    row(table, ["", "Bản rõ (PyTorch)", "Bản mã hóa (FHE)", "Chênh lệch"], "th");
    for (const [name, key, fhe] of [["Handgun", "handgun", e.handgun], ["Knife", "knife", e.knife]]) row(table, [name, signed(e.plain[key]), signed(fhe), fmt(Math.abs(fhe - e.plain[key]), 3)]);
    row(table, ["Dự đoán", e.plain.prediction, e.prediction, e.plain.prediction === e.prediction ? "✔ khớp" : "✘ khác"]);
  } else row(table, ["Không chạy được mô hình bản rõ trên máy này, nên bỏ qua bước đối chiếu."]);
  $("card-plain").hidden = false;
  const sum = $("summary"); sum.replaceChildren();
  const t = document.createElement("table"); t.className = "compare";
  row(t, ["Bước", "Thời gian"], "th", ["", "num"]);
  row(t, ["Mã hóa ở client", fmt(e.encrypt_seconds, 1) + " s"], "td", ["", "num"]);
  row(t, ["Suy luận trên bản mã", fmt(e.infer_seconds, 1) + " s"], "td", ["", "num"]);
  row(t, ["Giải mã ở client", fmt(e.decrypt_seconds, 1) + " s"], "td", ["", "num"]);
  sum.append(t);
  const split = document.createElement("table"); split.className = "compare";
  row(split, ["Trong thời gian suy luận", "Giây", "Tỷ lệ"], "th", ["", "num", "num"]);
  for (const x of e.time_split) row(split, [SPLIT_NAMES[x.kind] || x.kind, fmt(x.seconds, 1), x.share === null ? "" : fmt(x.share, 1) + "%"], "td", ["", "num", "num"]);
  sum.append(split);
  $("summarylinks").replaceChildren();
  const a = document.createElement("a"); a.href = `/runs/${e.run_name}/`; a.target = "_blank"; a.rel = "noopener"; a.textContent = "Mở nhật ký chi tiết của lần chạy này";
  $("summarylinks").append(a); $("card-summary").hidden = false;
}

// ------------------------------------------------------------------ wiring

async function cancel() { if (jobId) await fetch(`/api/jobs/${jobId}/cancel`, { method: "POST" }); }

function wire() {
  const drop = $("drop"), file = $("file");
  drop.addEventListener("click", (e) => { if (e.target !== file) file.click(); });
  drop.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); file.click(); } });
  file.addEventListener("change", () => chooseFile(file.files[0]));
  for (const t of ["dragenter", "dragover"]) drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); });
  for (const t of ["dragleave", "drop"]) drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("over"); });
  drop.addEventListener("drop", (e) => chooseFile(e.dataTransfer.files[0]));
  $("start").onclick = start; $("cancel").onclick = cancel; $("cancelq").onclick = cancel; $("gatecancel").onclick = cancel;
  $("again").onclick = reset; $("again2").onclick = reset;
  document.querySelectorAll(".filters button").forEach((b) => b.addEventListener("click", () => {
    if (!state) return; state.filter = b.dataset.kind;
    document.querySelectorAll(".filters button").forEach((x) => x.classList.toggle("on", x === b)); renderLog();
  }));
}

async function init() {
  wire(); refreshMachine(); setInterval(refreshMachine, 5000);
  const saved = store.get("fhe_job");
  if (saved) {
    const r = await fetch("/api/jobs/" + saved);
    if (r.ok) attach(saved); else store.set("fhe_job", null);
  }
}
init();
