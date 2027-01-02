// Script của portal. Mọi trang vẫn xem được khi tắt JavaScript; script chỉ thêm phần tiện dụng.
const $ = (q, root = document) => root.querySelector(q), $$ = (q, root = document) => [...root.querySelectorAll(q)];
let dirty = false, leaving = false;
document.addEventListener('input', e => { if (!e.target.closest('.search')) dirty = true; });

function toast(kind, text) {
  $('.toast')?.remove();
  const box = document.createElement('div');
  box.className = 'toast ' + kind; box.setAttribute('role', 'status'); box.textContent = text; document.body.append(box);
}

// --- hộp xác nhận và chống bấm hai lần ---
const ask = $('#ask');
let pending = null, by = null;
ask.addEventListener('click', e => {
  const answer = e.target.value;
  if (!answer) return;
  ask.close();
  if (answer === 'yes' && pending) { pending.dataset.ok = '1'; pending.requestSubmit(by); }
  pending = by = null;
});
document.addEventListener('submit', e => {
  const form = e.target;
  if (form.method !== 'post' || form.dataset.upload || e.defaultPrevented) return;
  const question = e.submitter?.dataset.confirm || form.dataset.confirm;
  if (question && !form.dataset.ok) {
    e.preventDefault(); pending = form; by = e.submitter; $('p', ask).textContent = question; ask.showModal(); return;
  }
  leaving = true;
  setTimeout(() => $$('button.btn:not([type=button])', form).forEach(b => b.disabled = true), 0);
});
addEventListener('pageshow', e => { if (e.persisted) location.reload(); });

// --- hộp thoại, menu ---
const openHash = () => { const box = location.hash.length > 1 && document.getElementById(decodeURIComponent(location.hash.slice(1))); if (box && box.tagName === 'DIALOG' && !box.open) box.showModal(); };
addEventListener('hashchange', openHash); openHash();
$$('dialog').forEach(d => d.addEventListener('close', () => { if (location.hash === '#' + d.id) history.replaceState(null, '', location.pathname + location.search); }));
document.addEventListener('click', e => {
  $$('details.menu[open]').forEach(d => { if (!d.contains(e.target)) d.open = false; });
  if (e.target.closest('[data-close]')) e.target.closest('dialog').close();
  if (e.target.closest('.toast.error')) e.target.closest('.toast').remove();
  const link = e.target.closest('a[href*="#"]');
  if (link && link.href === location.href) openHash();
  const side = $('#menu');
  if (e.target.closest('[data-menu]')) { e.preventDefault(); side.classList.add('open'); $('nav a', side).focus(); }
  else if (side.classList.contains('open') && !side.contains(e.target)) side.classList.remove('open');
});
document.addEventListener('keydown', e => { if (e.key === 'Escape') { $$('details.menu[open]').forEach(d => d.open = false); if ($('#menu').classList.contains('open')) { $('#menu').classList.remove('open'); $('[data-menu]').focus(); } } });
document.addEventListener('error', e => { if (e.target.matches?.('.thumb img')) e.target.remove(); }, true);

document.addEventListener('click', async e => {
  const copy = e.target.closest('[data-copy]');
  if (!copy) return;
  const code = $('code', copy.closest('.raw'));
  try { await navigator.clipboard.writeText(code.textContent); toast('ok', 'Đã sao chép'); }
  catch { getSelection().selectAllChildren(code); toast('error', 'Trình duyệt chặn sao chép. Đã bôi đen, hãy nhấn Ctrl+C.'); }
});

// --- ô nhập ---
const money = v => v.toFixed(2).replace('.', ',');
function slide(input) {
  input.style.setProperty('--v', (input.value - input.min) * 100 / (input.max - input.min) + '%');
  const shown = $('output', input.parentElement); if (shown) shown.textContent = input.value;
  if (input.dataset.price) {
    const cost = money(input.value * input.dataset.price);
    $('.cost', input.form).textContent = cost; input.form.dataset.confirm = `Gửi cho MUSE? Phí khoảng ${cost} USD.`;
  }
}
$$('input[type=range]').forEach(i => { slide(i); i.addEventListener('input', () => slide(i)); });
$$('[data-count]').forEach(area => {
  const button = $(`[form=${area.form.id}]`), plain = button.textContent;
  const show = () => { const n = area.value.split('\n').filter(x => x.trim()).length; button.textContent = n ? area.dataset.count.replace('{n}', n) : plain; };
  area.addEventListener('input', show); show();
});
$$('[data-size]').forEach(area => area.addEventListener('input', () => $('.size', area.closest('.card')).textContent = area.value.length + ' ký tự'));
$$('[data-shared]').forEach(area => area.addEventListener('input', () => $$('.own textarea', area.form).forEach(t => t.value = area.value)));
$$('[data-add]').forEach(b => b.onclick = () => {
  const area = b.closest('form').prompt, text = area.value.trim();
  area.value = (text ? text.replace(/[.,]$/, '') + ', ' : '') + b.dataset.add; area.focus(); dirty = true;
});
$$('[data-prompt]').forEach(b => b.onclick = () => {
  const form = $('form[action="/portal/muse/create"]');
  form.prompt.value = b.dataset.prompt; form.caption.value = b.dataset.caption; form.prompt.focus(); form.scrollIntoView(); dirty = true;
});
$$('[data-notes]').forEach(list => list.addEventListener('change', () => {
  const note = $('.gap', list.form); note.textContent = list.selectedOptions[0].dataset.note; note.hidden = !note.textContent;
}));

// --- lời thoại đọc bằng ElevenLabs: nghe xong mới gửi được lệnh tính phí ---
$$('[data-voice-box]').forEach(box => {
  const form = box.closest('form'), go = $('[data-speak]', box), heard = $('[data-heard]', box), note = $('[data-length]', box);
  const range = form.seconds, least = range?.min, seconds = v => v.toFixed(1).replace('.', ',') + ' giây';
  let made = null;
  // Hộp thoại che mất thông báo của trang nên đưa thông báo vào trong.
  const say = text => { toast('error', text); box.closest('dialog')?.append($('.toast')); };
  const length = () => {
    if (!made) return;
    const gap = range ? range.value - made.seconds : 0;
    note.textContent = `Giọng dài ${seconds(made.seconds)}. ` + (made.note || (gap >= 1 ? `Video dài hơn giọng ${seconds(gap)}: MUSE vẫn quay phần dư nhưng không có lời thoại.` : ''));
  };
  const clear = () => {
    made = null; form.sound.value = ''; heard.hidden = true; $('audio', box).pause();
    if (range) { range.min = least; slide(range); }
  };
  form.line.addEventListener('input', clear);
  document.addEventListener('voice-changed', clear);
  range?.addEventListener('input', length);
  $$('[name=audio]', form).forEach(r => {
    const show = () => { box.hidden = form.audio.value !== 'voice'; if (box.hidden) clear(); };
    r.addEventListener('change', show); show();
  });
  go.onclick = async () => {
    if (!form.line.value.trim()) { say('Nhập lời thoại trước'); form.line.focus(); return; }
    const label = go.innerHTML, body = new URLSearchParams({line: form.line.value});
    if (box.dataset.video) body.set('video', box.dataset.video);
    clear(); go.disabled = true; go.textContent = 'Đang đọc…'; form.line.readOnly = true;
    try {
      const r = await fetch('/portal/muse/voice', {method: 'POST', body}), d = await r.json();
      if (!r.ok) say(d.error);
      else if (range && d.need > range.max) say(`Giọng dài ${seconds(d.seconds)}, video MUSE tối đa ${range.max} giây. Hãy rút ngắn lời thoại.`);
      else {
        made = d; if (d.fits !== false) form.sound.value = d.id;
        $('audio', box).src = d.url; heard.hidden = false;
        if (range) { range.min = d.need; range.value = d.need; slide(range); }
        length();
      }
    } catch { say('Không gọi được máy chủ'); }
    go.innerHTML = label; go.disabled = false; form.line.readOnly = false;
  };
  form.addEventListener('submit', e => {
    if (box.hidden || form.sound.value) return;
    e.preventDefault(); say(made ? 'Giọng dài hơn video, hãy rút ngắn lời thoại.' : 'Bấm Tạo giọng để nghe trước khi gửi.'); go.focus();
  });
});
$$('[data-suggest]').forEach(b => {
  const form = b.closest('form'), back = $('[data-restore]', form), label = b.innerHTML;
  let old = '';
  b.onclick = async () => {
    const prompt = form.prompt.value.trim();
    if (!prompt) { toast('error', 'Nhập Mô tả cảnh quay trước'); form.prompt.focus(); return; }
    b.disabled = true; b.textContent = 'Đang viết…';
    try {
      const r = await fetch('/portal/muse/caption', {method: 'POST', body: new URLSearchParams({prompt})}), d = await r.json();
      if (r.ok) {
        old = form.caption.value; form.caption.value = d.caption; dirty = true; back.hidden = !old.trim();
      } else toast('error', d.error);
    } catch { toast('error', 'Không gọi được máy chủ'); }
    b.innerHTML = label; b.disabled = false;
  };
  back.onclick = () => { form.caption.value = old; back.hidden = true; };
});
$$('[data-auto] input').forEach(i => i.addEventListener('change', () => i.form.requestSubmit()));
$$('[data-submit]').forEach(i => i.addEventListener('change', () => i.form.requestSubmit()));

// Công tắc quyền: lưu ngay, lần lượt từng lần bấm; lưu hỏng thì trả công tắc về chỗ cũ.
$$('form[data-live]').forEach(form => {
  let queue = Promise.resolve();
  form.addEventListener('change', e => {
    const box = e.target, body = new URLSearchParams(new FormData(form));
    queue = queue.then(async () => {
      try {
        const res = await fetch(form.action, {method: 'POST', body});
        const note = new DOMParser().parseFromString(await res.text(), 'text/html').querySelector('.toast');
        if (!res.ok || !res.url.includes('/portal/users') || note?.classList.contains('error')) throw new Error(note?.textContent);
        toast('ok', note?.textContent || 'Đã lưu');
      } catch (error) { box.checked = !box.checked; toast('error', error.message && !(error instanceof TypeError) ? error.message : 'Chưa lưu được, hãy tải lại trang rồi thử lại.'); }
      dirty = false;
    });
  });
});

// --- tải tệp ---
function send(form, file, show) {
  return new Promise((done, fail) => {
    if (file.size > 200e6) return fail(new Error(`${file.name}: lớn hơn 200 MB`));
    const q = new URLSearchParams({name: file.name});
    if (form.caption) { q.set('caption', form.caption.value); if (form.ai.checked) q.set('ai', '1'); }
    const x = new XMLHttpRequest();
    x.open('PUT', form.dataset.upload + '?' + q);
    x.upload.onprogress = p => { if (p.lengthComputable) show(p.loaded / p.total); };
    x.onload = () => { let d = {}; try { d = JSON.parse(x.responseText); } catch { } x.status === 201 ? done(d.next) : fail(new Error(`${file.name}: ${d.error || 'tải lên lỗi ' + x.status}`)); };
    x.onerror = () => fail(new Error('Mất kết nối khi tải lên'));
    x.send(file);
  });
}
$$('form[data-upload]').forEach(form => {
  const bar = $('progress', form), alert = $('.alert', form), label = $('.drop b', form), plain = label.textContent;
  let busy = false;
  const start = async () => {
    const files = [...form.file.files], button = $('button:not([type=button])', form), failed = [];
    if (!files.length || busy) return;
    busy = true; alert.hidden = true; bar.hidden = false; if (button) button.disabled = true;
    let next = '';
    for (const [i, file] of files.entries()) {
      label.textContent = files.length > 1 ? `Đang tải ${i + 1}/${files.length}: ${file.name}` : `Đang tải: ${file.name}`;
      try { next = await send(form, file, part => bar.value = (i + part) * 100 / files.length); } catch (error) { failed.push(error.message); }
    }
    busy = false;
    if (!failed.length) { dirty = false; location.href = next; return; }
    alert.textContent = failed.join('. ') + (next ? '. Các tệp khác đã tải xong, tải lại trang để xem.' : ''); alert.hidden = false; bar.hidden = true; label.textContent = plain; if (button) button.disabled = false;
    if (form.hasAttribute('data-now')) form.reset();
  };
  form.addEventListener('submit', e => { e.preventDefault(); start(); });
  form.file.addEventListener('change', () => { if (form.hasAttribute('data-now')) start(); else label.textContent = form.file.files[0]?.name || plain; });
  const drop = $('.drop', form);
  drop.ondragover = e => { e.preventDefault(); drop.classList.add('over'); };
  drop.ondragleave = () => drop.classList.remove('over');
  drop.ondrop = e => { e.preventDefault(); drop.classList.remove('over'); form.file.files = e.dataTransfer.files; form.file.dispatchEvent(new Event('change', {bubbles: true})); };
});

// --- ảnh nền ---
const view = $('#view');
$$('[data-view]').forEach(b => b.onclick = () => {
  const item = document.createElement(b.dataset.kind === 'clip' ? 'video' : 'img');
  if (b.dataset.kind === 'clip') { item.controls = item.autoplay = item.playsInline = true; item.muted = !('sound' in b.dataset); }
  item.src = b.dataset.view; $('div', view).replaceChildren(item); view.showModal();
});
view?.addEventListener('close', () => $('div', view).replaceChildren());
const find = $('[data-find]');
if (find) {
  let only = '';
  const filter = () => {
    let n = 0;
    $$('.asset').forEach(a => { a.hidden = !!(only && a.dataset.kind !== only) || !a.dataset.name.includes(find.value.trim().toLowerCase()); n += !a.hidden; });
    $('[data-none]').hidden = n > 0;
  };
  find.addEventListener('input', filter);
  $$('[data-only]').forEach(b => b.onclick = () => { only = b.dataset.only; $$('[data-only]').forEach(x => x.classList.toggle('here', x === b)); filter(); });
}

// --- nghe thử giọng ---
const audio = new Audio();
let source = null;
const time = s => Number.isFinite(s) ? Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0') : '0:00';
function paint() {
  if (!source) return;
  const row = source.parentElement, bars = $$('.wave i', row), part = audio.duration ? audio.currentTime / audio.duration : 0;
  source.classList.toggle('on', !audio.paused);
  bars.forEach((b, i) => b.classList.toggle('past', part > 0 && i < part * bars.length));
  const clock = $('time', row); if (clock) clock.textContent = `${time(audio.currentTime)} / ${time(audio.duration)}`;
}
['play', 'pause', 'timeupdate', 'loadedmetadata', 'ended'].forEach(n => audio.addEventListener(n, paint));
document.addEventListener('click', e => {
  const b = e.target.closest('[data-src]');
  if (!b) return;
  if (source !== b) { audio.pause(); audio.currentTime = 0; paint(); source?.classList.remove('on'); source = b; audio.src = b.dataset.src; }
  if (audio.paused) audio.play().catch(() => { paint(); toast('error', 'Không phát được đoạn nghe thử.'); }); else audio.pause();
});

// --- lịch: kéo video vào ngày ---
const pick = $('#pick'), slot = day => day + 'T18:00';
function plan(day) {
  const soon = day && new Date(Date.now() + 9e5), when = day && slot(day);
  $('[data-for]', pick).textContent = day ? `Ngày ${day.split('-').reverse().join('/')}. Chọn video, xem lại rồi duyệt.` : 'Xem lại video, chọn giờ rồi duyệt.';
  $$('[data-pick]', pick).forEach(a => a.href = a.pathname + (when ? '?when=' + when : ''));
  pick.showModal();
}
$$('[data-day]').forEach(b => b.onclick = () => plan(b.dataset.day));
let dragged = null;
$$('[draggable=true]').forEach(card => {
  card.addEventListener('dragstart', e => { dragged = card; e.dataTransfer.setData('text/plain', ''); e.dataTransfer.effectAllowed = 'move'; });
  card.addEventListener('dragend', () => { dragged = null; $$('.day.over').forEach(d => d.classList.remove('over')); });
});
$$('[data-drop]').forEach(day => {
  day.addEventListener('dragover', e => { if (dragged) { e.preventDefault(); day.classList.add('over'); } });
  day.addEventListener('dragleave', e => { if (!day.contains(e.relatedTarget)) day.classList.remove('over'); });
  day.addEventListener('drop', e => {
    e.preventDefault();
    if (!dragged) return;
    if (dragged.dataset.video) { location.href = `/portal/video/${dragged.dataset.video}?when=${slot(day.dataset.drop)}`; return; }
    if (day.contains(dragged)) return;
    const form = $('form[action$="/reschedule"]', dragged), old = form.when.value || slot('');
    form.when.value = day.dataset.drop + 'T' + old.split('T')[1];
    if (!form.reportValidity()) { $$('details', dragged).forEach(d => d.open = true); return; }
    form.dataset.confirm = `Chuyển bài này sang ${old.split('T')[1]} ngày ${day.dataset.drop.split('-').reverse().join('/')}?`;
    form.requestSubmit($('button', form));
  });
});

// --- cấu hình ---
const setup = $('form[data-settings]');
if (setup) {
  const choose = () => {
    const wanted = location.hash.slice(1), name = $(`.sections a[href="#${CSS.escape(wanted)}"]`) ? wanted : 'ai';
    $$('.sections a').forEach(a => a.classList.toggle('here', a.hash === '#' + name));
    $$('section', setup).forEach(s => s.classList.toggle('here', s.id === name));
    setup.action = '/portal/settings#' + name;  // lưu xong quay lại đúng mục
  };
  $$('.sections a').forEach(a => a.onclick = e => { e.preventDefault(); history.replaceState(null, '', a.hash); choose(); });
  addEventListener('hashchange', choose); choose();
  const state = $('footer .st', setup), plain = state.textContent;
  const fields = [...setup.elements].filter(f => f.name && f.type !== 'hidden');
  const start = new Map(fields.map(f => [f, f.type === 'checkbox' || f.type === 'radio' ? f.checked : f.value]));
  const count = () => {
    const changed = new Set(fields.filter(f => (f.type === 'checkbox' || f.type === 'radio' ? f.checked : f.value) !== start.get(f)).map(f => f.name)).size;
    state.textContent = changed ? `${changed} thay đổi chưa lưu` : plain; state.classList.toggle('warn', changed > 0); dirty = changed > 0;
  };
  setup.addEventListener('input', count); setup.addEventListener('change', count);
  setup.addEventListener('reset', () => setTimeout(() => { $$('input[type=range]', setup).forEach(slide); count(); }, 0));
  setup.addEventListener('invalid', e => { history.replaceState(null, '', '#' + e.target.closest('section').id); choose(); }, true);
  count();
  addEventListener('beforeunload', e => { if (dirty && !leaving) e.preventDefault(); });
  $$('[data-change]').forEach(b => b.onclick = () => {
    const input = $('input', b.parentElement), hidden = input.type === 'password';
    input.focus();
    if (b.textContent === 'Thay khóa') { b.textContent = 'Hiện'; return; }
    input.type = hidden ? 'text' : 'password'; b.textContent = hidden ? 'Ẩn' : 'Hiện';
  });
  $$('[data-test]').forEach(b => b.onclick = async () => {
    const out = $('.result', b.closest('section')), mark = $(`.sections a[href="#${b.dataset.test}"] .st`);
    if (dirty) { out.className = 'result bad'; out.textContent = 'Hãy lưu thay đổi trước khi kiểm tra.'; return; }
    b.disabled = true; out.className = 'result'; out.textContent = 'Đang kiểm tra…';
    try {
      const d = await (await fetch('/portal/test/' + b.dataset.test, {method: 'POST'})).json();
      out.className = 'result ' + (d.ok ? 'ok' : 'bad'); out.textContent = d.message || d.error;
      if (mark && d.message) { mark.className = 'st ' + (d.ok ? 'ok' : 'bad'); mark.textContent = d.ok ? 'Đã kết nối' : 'Lỗi kết nối'; }
    } catch { out.className = 'result bad'; out.textContent = 'Không gọi được máy chủ'; }
    b.disabled = false;
  });
}
const picker = $('[data-picker]');
if (picker) {
  const box = document.createElement('dialog');
  box.className = 'picker'; box.innerHTML = '<button type="button" class="btn">Đóng</button><h2>Chọn giọng đọc</h2><div></div>'; document.body.append(box);
  const area = $('div', box);
  const load = async url => {
    area.textContent = 'Đang tải danh sách giọng…';
    try {
      const part = new DOMParser().parseFromString(await (await fetch(url)).text(), 'text/html').getElementById('voice-picker');
      if (!part) { location.href = url; return; }
      area.replaceChildren(part);
    } catch { area.textContent = 'Không tải được danh sách giọng.'; }
  };
  // Trang thử: lưu giọng rồi chỉ thay phần tên giọng, để không mất chữ đang gõ.
  const swap = async form => {
    const go = $('button', form); go.disabled = true;
    try {
      const doc = new DOMParser().parseFromString(await (await fetch(form.action, {method: 'POST', body: new URLSearchParams(new FormData(form))})).text(), 'text/html');
      const part = doc.getElementById(picker.dataset.picker), said = $('.toast', doc);
      if (!part) { location.reload(); return; }
      const bad = said?.classList.contains('error');
      if (!bad) { document.getElementById(picker.dataset.picker).replaceWith(part); box.close(); document.dispatchEvent(new Event('voice-changed')); }
      if (said) { toast(bad ? 'error' : 'ok', said.textContent); if (bad) box.append($('.toast')); }
    } catch { toast('error', 'Không gọi được máy chủ'); box.append($('.toast')); }
    go.disabled = false;
  };
  picker.onclick = e => { e.preventDefault(); box.showModal(); load(picker.href); };
  box.firstElementChild.onclick = () => box.close();
  box.addEventListener('close', () => audio.pause());
  box.addEventListener('click', e => { const a = e.target.closest('a[href^="' + picker.pathname + '"]'); if (a) { e.preventDefault(); load(a.href); } });
  box.addEventListener('submit', e => {
    const form = e.target;
    if (form.method === 'get') { e.preventDefault(); load(picker.pathname + '?' + new URLSearchParams(new FormData(form))); return; }
    if (picker.dataset.picker) { e.preventDefault(); swap(form); return; }
    if (dirty) { e.preventDefault(); toast('error', 'Hãy lưu hoặc bỏ thay đổi trong Cấu hình trước khi đổi giọng.'); return; }
    const back = document.createElement('input'); back.type = 'hidden'; back.name = 'back'; back.value = 'settings'; form.append(back);
  });
}

// --- dự án video: tự lưu kịch bản, danh sách giọng nằm ngay trong trang ---
const story = $('#story');
if (story) {
  const state = $('[data-state]');
  let timer = 0, queue = Promise.resolve(true);
  const save = () => {
    clearTimeout(timer); timer = 0; dirty = false;
    const body = new URLSearchParams(new FormData(story));
    return queue = queue.then(async () => {
      state.textContent = 'Đang lưu…';
      try {
        const r = await fetch(story.dataset.save, {method: 'POST', body}), d = await r.json();
        if (!r.ok) throw new Error(d.error);
        for (const [key, text] of Object.entries(d)) $$(`[data-sum=${key}]`).forEach(x => x.textContent = text);
        state.textContent = 'Đã lưu'; return true;
      } catch (error) { dirty = true; state.textContent = 'Chưa lưu được'; toast('error', error instanceof TypeError ? 'Không gọi được máy chủ, nội dung chưa được lưu' : error.message); return false; }
    });
  };
  story.addEventListener('input', e => {
    const name = e.target.name || '', cast = name.match(/^cast_(\d+)_name$/);
    if (cast) $$(`.speaker option[value="${cast[1]}"]`, story).forEach(o => o.textContent = e.target.value || 'Chưa đặt tên');
    if (name.endsWith('_cast')) e.target.className = 'speaker k' + (e.target.selectedIndex - 1);
    state.textContent = ''; clearTimeout(timer); timer = setTimeout(save, 800);
  });
  story.addEventListener('submit', e => { if (!e.defaultPrevented) { clearTimeout(timer); timer = 0; } });
  document.addEventListener('click', async e => {  // chuyển trang khi chưa kịp lưu: lưu xong rồi đi
    const a = e.target.closest('a[href^="/"]');
    if (!a || !timer || e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault(); if (await save()) location.href = a.href;
  });
  addEventListener('pagehide', () => { if (timer) navigator.sendBeacon(story.dataset.save, new URLSearchParams(new FormData(story))); });
}
const side = $('[data-voices]');
if (side) {
  const load = async url => {
    side.setAttribute('aria-busy', 'true');
    try {
      const part = new DOMParser().parseFromString(await (await fetch(url)).text(), 'text/html').getElementById('voice-picker');
      if (!part) throw new Error();
      audio.pause(); side.replaceChildren(part);
    } catch { side.textContent = 'Không tải được danh sách giọng. Hãy tải lại trang.'; }
    side.removeAttribute('aria-busy');
  };
  const path = new URL(side.dataset.voices, location.href).pathname;
  side.addEventListener('click', e => { const a = e.target.closest(`a[href^="${path}"]`); if (a) { e.preventDefault(); load(a.href); } });
  side.addEventListener('submit', e => { if (e.target.method === 'get') { e.preventDefault(); load(path + '?' + new URLSearchParams(new FormData(e.target))); } });
  load(side.dataset.voices);
}

// --- duyệt toàn màn hình ---
const reel = $('.reel');
if (reel) {
  const clip = $('video', reel), toggle = () => clip.paused ? clip.play().catch(() => { }) : clip.pause();
  $('.tap', reel).onclick = toggle; clip.onclick = toggle;
  ['play', 'pause'].forEach(n => clip.addEventListener(n, () => reel.classList.toggle('playing', !clip.paused)));
  clip.addEventListener('timeupdate', () => { $('.track u', reel).style.width = clip.currentTime * 100 / clip.duration + '%'; $('.track span', reel).textContent = time(clip.currentTime) + ' / ' + time(clip.duration); });
  clip.addEventListener('loadedmetadata', () => $('.track span', reel).textContent = '0:00 / ' + time(clip.duration));
  $('.mute', reel).onclick = e => { clip.muted = !clip.muted; e.currentTarget.classList.toggle('off', clip.muted); };
  const form = $('.publish', reel), edit = $('[data-edit]', reel), line = $('[data-plan]', reel);
  if (!form) edit.hidden = true;
  else {
    edit.onclick = () => { edit.lastChild.textContent = form.classList.toggle('edit') ? 'Xong' : 'Sửa'; };
    form.addEventListener('input', () => {
      const names = $$('[name=platform]:checked', form).map(i => $('b', i.parentElement).textContent).join(', ') || 'Chưa chọn kênh';
      const [day, hour] = form.when.value.split('T');
      line.textContent = names + ' · ' + (day ? `${day.split('-').reverse().slice(0, 2).join('/')} ${hour}` : 'chưa chọn giờ');
    });
    form.addEventListener('invalid', () => { form.classList.add('edit'); edit.lastChild.textContent = 'Xong'; }, true);
  }
}

// --- tự cập nhật khi có việc đang chạy ---
if (document.body.dataset.refresh) setInterval(() => {
  const playing = $$('video,audio').some(v => !v.paused) || !audio.paused;
  if (!dirty && !playing && !leaving && !document.hidden && !$('dialog[open]') && !$('details.menu[open]') && !document.activeElement?.matches('input,textarea,select')) location.reload();
}, 5000);
