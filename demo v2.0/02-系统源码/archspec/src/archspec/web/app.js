/* ============================================================
   建筑规范检索与合规辅助系统 — 前端交互
   结构：状态 -> 渲染 -> 事件；不引入框架，保持零构建依赖。
   ============================================================ */

const state = {
  project: null,
  projects: [],
  domains: [],
  currentDomain: null,
  conditions: {},
  hits: [],
  selectedHit: null,
  refTrail: [],
  judgment: null,
  items: [],
  presets: [],
  keywords: [],
  compare: [],
  rightView: 'single',
};

const COMPARE_MAX = 3;

/* ------------------------------ 工具 ------------------------------ */
const $ = (id) => document.getElementById(id);
const api = async (url, opts = {}) => {
  const res = await fetch(url, opts);
  if (!res.ok) {
    let detail = res.statusText;
    try { const j = await res.json(); detail = j.detail || detail; } catch (_) {}
    throw new Error(detail);
  }
  return res.status === 204 ? null : res.json();
};

const toast = (msg) => {
  const el = $('toast');
  el.textContent = msg;
  el.classList.add('show');
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.remove('show'), 2400);
};

const esc = (s) => String(s ?? '')
  .replace(/&/g, '&amp;').replace(/</g, '&lt;')
  .replace(/>/g, '&gt;').replace(/"/g, '&quot;');

const VERDICT_LABEL = {
  answered: '可给出结论',
  partial: '待补条件',
  gap: '证据缺口',
};
const VERDICT_CLASS = { answered: 'ok', partial: 'partial', gap: 'gap' };

/* ------------------------------ 顶栏统计 ------------------------------ */
async function loadOverview() {
  try {
    const o = await api('/api/overview');
    $('topStats').innerHTML = `
      <span>规范 <b>${o.standards}</b> 部</span>
      <span>可检索 <b>${o.standards_ready}</b></span>
      <span>条文 <b>${o.index?.clauses ?? 0}</b> 条</span>
      <span>项目 <b>${o.projects}</b></span>
      <span>待办缺口 <b>${o.open_gaps}</b></span>`;
  } catch (e) { console.warn(e); }
}

/* ------------------------------ 项目 ------------------------------ */
async function loadProjects() {
  const data = await api('/api/projects');
  state.projects = data.items;
  const sel = $('projectSelect');
  sel.innerHTML = '<option value="">（未选择）</option>' +
    state.projects.map((p) =>
      `<option value="${p.id}">${esc(p.name)}${p.city ? ' · ' + esc(p.city) : ''}</option>`
    ).join('');
  if (state.project) sel.value = state.project.id;
}

async function selectProject(id) {
  if (!id) {
    state.project = null;
    state.items = [];
    state.conditions = {};
    // 切换项目后条件域可能变化，清空避免拿旧域渲染
    state.currentDomain = null;
    renderProject();
    renderChecklist();
    $('conditionsPanel').classList.add('hidden');
    return;
  }
  state.project = await api(`/api/projects/${id}`);
  // 项目里保存的是用户确认过的条件，可能是空对象。
  // 不要在这里把「自动带入值」写进 conditions —— 那样会让后端
  // 无法区分「用户填的」与「项目带的」，界面上的「来自项目」标记就没了。
  state.conditions = { ...(state.project.conditions || {}) };
  state.items = (await api(`/api/projects/${id}/items`)).items;
  renderProject();
  renderChecklist();
}

function renderProject() {
  const card = $('projectCard');
  if (!state.project) {
    card.classList.add('hidden');
    return;
  }
  card.classList.remove('hidden');
  const p = state.project;
  const rows = [
    ['名称', p.name],
    ['编号', p.code || '—'],
    ['城市', p.city || '—'],
    ['建筑类型', p.building_type || '—'],
    ['设计阶段', p.design_stage || '—'],
    ['建筑高度', p.height_m != null ? p.height_m + ' m' : '—'],
    ['地上层数', p.floors != null ? p.floors + ' 层' : '—'],
    ['耐火等级', p.fire_rating || '—'],
    ['灭火系统', p.sprinkler || '—'],
    ['核查条目', p.item_count + ' 条'],
  ];
  $('projectMeta').innerHTML = rows
    .map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join('');
}

/* ------------------------------ 条件域 ------------------------------ */
async function loadDomains() {
  state.domains = (await api('/api/domains')).items;
}

async function detectDomain(question, terms = []) {
  if (!question || !question.trim()) return null;
  try {
    // 带上 project_id：能由项目信息带入的条件，后端直接填好返回
    const pid = state.project?.id || '';
    const url = `/api/domains/suggest?question=${encodeURIComponent(question)}`
      + (terms.length ? `&extra_terms=${encodeURIComponent(terms.join(','))}` : '')
      + (pid ? `&project_id=${encodeURIComponent(pid)}` : '');
    const d = await api(url);
    if (!d.domain) return null;
    return d;
  } catch (_) { return null; }
}

function renderConditions() {
  const panel = $('conditionsPanel');
  const domain = state.currentDomain;
  if (!domain) {
    panel.classList.add('hidden');
    return;
  }
  panel.classList.remove('hidden');
  $('condTitle').textContent = '判定条件';
  $('condDomain').textContent = domain.domain_name || domain.name;
  $('condHint').textContent =
    `${domain.description}。带 * 为必需项；已从项目信息带入的直接填好，无需重填。`;

  const fields = domain.fields || [];
  $('condGrid').innerHTML = fields.map((f) => {
    // 优先用用户已确认的值，其次用后端建议值
    const val = state.conditions[f.key] ?? f.value ?? '';
    // auto 由后端标注：该值来自项目而非用户手填。
    // 注意不能写成 !state.conditions[f.key] —— 下面会把自动值同步进
    // state.conditions，那样第二轮渲染时标记就消失了。
    const auto = !!f.auto;
    const opts = f.options.length
      ? `<select data-key="${f.key}" class="${auto ? 'auto-filled' : ''}">
           <option value="">请选择</option>
           ${f.options.map((o) =>
             `<option ${val === o ? 'selected' : ''}>${esc(o)}</option>`).join('')}
         </select>`
      : `<input type="text" data-key="${f.key}" value="${esc(val)}"
                class="${auto ? 'auto-filled' : ''}">`;
    const badge = auto
      ? `<span class="auto-badge" title="${esc(f.note || '')}">来自项目</span>`
      : '';
    const note = f.note && auto
      ? `<div class="hint auto-note">${esc(f.note)}</div>`
      : (f.hint ? `<div class="hint" style="margin-top:3px">${esc(f.hint)}</div>` : '');
    return `<div class="field">
      <label>${esc(f.label)}<span class="req">*</span>${badge}</label>
      ${opts}
      ${note}
    </div>`;
  }).join('');

  // 自动带入的值同步进 conditions，使其直接参与判定
  fields.forEach((f) => {
    if (f.auto && f.value && !state.conditions[f.key]) {
      state.conditions[f.key] = f.value;
    }
  });

  $('condGrid').querySelectorAll('[data-key]').forEach((el) => {
    el.addEventListener('change', () => {
      state.conditions[el.dataset.key] = el.value;
      // 用户改动后取消「来自项目」标记
      el.classList.remove('auto-filled');
      const b = el.closest('.field')?.querySelector('.auto-badge');
      if (b) b.remove();
      const n = el.closest('.field')?.querySelector('.auto-note');
      if (n) n.remove();
    });
  });

  loadPresets();
}

async function loadPresets() {
  if (!state.currentDomain) return;
  const data = await api(`/api/presets?domain_key=${state.currentDomain.domain}`);
  state.presets = data.items;
  $('presetList').innerHTML = state.presets.map((p) =>
    `<span class="preset-chip" data-id="${p.id}">${esc(p.name)}</span>`
  ).join('');
  $('presetList').querySelectorAll('.preset-chip').forEach((chip) => {
    chip.addEventListener('click', async () => {
      const preset = state.presets.find((p) => p.id === chip.dataset.id);
      if (!preset) return;
      state.conditions = { ...state.conditions, ...preset.conditions };
      renderConditions();
      toast(`已套用预设「${preset.name}」`);
    });
  });
}

/* ------------------------------ 检索 ------------------------------ */

const kwTerms = () => state.keywords.map((k) => k.term);

async function extractKeywords() {
  const query = $('query').value.trim();
  if (!query) { toast('请输入查询内容'); return; }
  $('btnKeywords').disabled = true;
  $('btnKeywords').textContent = '提取中…';
  try {
    const data = await api('/api/keywords', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query }),
    });
    state.keywords = data.terms;
    const providerName = { llm: '大模型', 'llm-fallback': '大模型不可用，已回落词典', offline: '离线词典' }[data.provider] || data.provider;
    $('kwProvider').textContent = `来源：${providerName}${data.note ? ' · ' + data.note : ''}`;
    renderKeywords();
    $('kwHint').textContent = state.keywords.length
      ? `已提取 ${state.keywords.length} 个术语，确认或删除后点「按这些词检索」`
      : (data.note || '未识别到规范术语');
  } catch (e) {
    toast('提取失败：' + e.message);
  } finally {
    $('btnKeywords').disabled = false;
    $('btnKeywords').textContent = 'AI 提取关键词';
  }
}

function renderKeywords() {
  const box = $('kwBox');
  if (!state.keywords.length) { box.classList.add('hidden'); return; }
  box.classList.remove('hidden');
  $('kwChips').innerHTML = state.keywords.map((k, i) =>
    `<span class="kw-chip" title="来源：${esc(k.source)}">`
    + `${esc(k.term)}<b class="kw-x" data-i="${i}">×</b></span>`
  ).join('');
  $('kwChips').querySelectorAll('.kw-x').forEach((x) => {
    x.addEventListener('click', () => {
      state.keywords.splice(Number(x.dataset.i), 1);
      renderKeywords();
      if (!state.keywords.length) clearKeywords();
    });
  });
}

function clearKeywords() {
  state.keywords = [];
  $('kwBox').classList.add('hidden');
  $('kwHint').textContent = '口语化问法可先转成规范术语再检索';
}

async function doSearch() {
  const query = $('query').value.trim();
  if (!query) { toast('请输入查询内容'); return; }

  const results = $('results');
  results.innerHTML = '<div class="empty-hint big"><span class="spinner"></span>检索中</div>';
  $('verdictBox').classList.add('hidden');
  $('coverageBox').classList.add('hidden');
  // 换问题后旧的对照条文已不对应，清掉避免拿上一轮的条文核对本轮结论
  state.compare = [];
  renderCompare();
  switchRightView('single');

  try {
    const terms = kwTerms();

    // 换问题即换条件域：先无条件清空上一轮的条件域与手填条件。
    //
    // 实测缺陷（条件域残留）：搜「采光」时弹出采光条件域，接着搜
    // 「保温」（四个条件域里没有保温，后端返回 null），但旧代码写的是
    // `else if (!state.currentDomain)` —— 此时 currentDomain 还留着采光的
    // 对象，条件既不清空、面板也不隐藏，于是界面继续显示采光条件。
    // 这会让用户以为保温问题需要填采光条件，判定口径也随之错乱。
    //
    // 正确语义：条件域属于「当前这个问题」，不属于「上一次搜索」。
    // 所以每次 doSearch 开头都重置，再按新问题的域重新填充。
    // 项目自带条件（building_type / fire_rating / sprinkler）会在后端
    // 通过 domains/suggest 重新自动带入，不受此处清空影响。
    state.currentDomain = null;
    state.conditions = {};
    $('conditionsPanel').classList.add('hidden');

    // 先取条件建议（带项目自动带入），保证条件区在检索前就绪
    const domain = await detectDomain(query, terms);
    if (domain) {
      state.currentDomain = domain;
      renderConditions();
    }

    const payload = { query, top_k: 10, extra_terms: terms,
      project_id: state.project?.id || null };
    const data = await api('/api/search', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    state.hits = data.hits;
    renderResults();

    // 条件化判定
    if ($('optJudge').checked) {
      const askData = await api('/api/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          question: query,
          conditions: state.conditions,
          top_k: 1,
          // 传 project_id 让后端能标注「来自项目」；但单次检索不写清单，
          // 写入只发生在用户点「加入清单」时。
          project_id: state.project?.id || null,
          persist: false,
          extra_terms: terms,
        }),
      });
      state.judgment = askData.judgment;

      // 后端返回了条件域定义——这是权威来源，直接用来渲染，
      // 避免前端本地状态缺失导致条件区空白。
      if (askData.domain) {
        state.currentDomain = {
          domain: askData.domain.key,
          domain_name: askData.domain.name,
          description: askData.domain.description,
          fields: askData.domain.fields,
        };
        renderConditions();
      }
      renderVerdict(askData.judgment);
      // 缺口时展示「该查哪本规范」
      renderCoverage(askData.coverage);
    }

    loadOverview();
  } catch (e) {
    results.innerHTML = `<div class="empty-hint big">检索失败：${esc(e.message)}</div>`;
  }
}

/** 把「该查哪本规范」渲染到缺口提示里。 */
function renderCoverage(cov) {
  const box = $('coverageBox');
  if (!box) return;
  if (!cov || (!cov.candidates || !cov.candidates.length)) {
    box.classList.add('hidden');
    box.innerHTML = '';
    return;
  }
  const missing = (cov.missing || []);
  const have = (cov.candidates || []).filter((c) => c.in_library);

  let html = `<div class="cov-head">该问题应由以下规范规定</div>`;
  // 推荐依据要说出口：原话查不到表时，是哪些术语把它救回来的。
  // 模型只负责翻译，书名仍来自人工核对的映射表 —— 这行就是这条边界。
  if (cov.matched_by && cov.matched_by.length) {
    const src = { llm: '大模型翻译', offline: '离线词典', confirmed: '你确认的提取词' }[cov.term_source] || '映射表';
    html += `<div class="cov-via">按术语「${esc(cov.matched_by.join('、'))}」查表（${src}）</div>`;
  }
  if (missing.length) {
    const pending = missing.filter((m) => m.registered).length;
    html += `<ul class="cov-list">`;
    missing.forEach((m) => {
      html += `<li class="cov-missing">
        <span class="cov-code">${esc(m.code)}</span>
        <span class="cov-name">《${esc(m.name)}》</span>
        <span class="cov-tag${m.registered ? ' registered' : ''}">${
          m.registered ? '题录已登记，正文待导入' : '正文未入库'}</span>
        ${m.status && m.status !== '现行'
          ? `<span class="cov-status" title="${esc(m.status_note || '')}">${esc(m.status)}</span>`
          : ''}
        ${m.scope ? `<div class="cov-scope">${esc(m.scope)}</div>` : ''}
      </li>`;
    });
    html += `</ul>
      <div class="cov-action">${
        pending === missing.length
          ? '这些规范的题录已在库内，下载官方 PDF 后在「规范库」页导入即可检索。'
          : '下载上述规范的 PDF，在「规范库」页导入后即可检索；连题录都没有的，先确认归口再导入。'
      }</div>`;
  }
  if (have.length) {
    html += `<div class="cov-have">已入库但本次未命中：`
      + have.map((c) => `${esc(c.code)}《${esc(c.name)}》`).join('、')
      + ` —— 建议换关键词或按条号检索。</div>`;
  }
  box.innerHTML = html;
  box.classList.remove('hidden');
}

/**
 * 条文与项目的相关度标签。
 *
 * 检索只说明「含查询词」，不说明「适用我这个项目」。
 * 标签帮用户快速看出哪条直接提到本项目类型，哪条只讲了别家。
 */
/**
 * 强制性条文标签。
 *
 * 强条是设计人第一件要看的事：违反强条在审查时是硬伤。
 * 数据来源是规范公告页的解析结果（clauses/mandatory.py），
 * 不是 PDF 字体 —— 实测这批 OCR 版 PDF 文本层无粗体标记。
 */
/**
 * 「需人工查表」标签。
 *
 * 地方文件常有「日照分析参数按照附表4的规定执行」这类条文 ——
 * 正文只说去查表，真正数值在表格里。系统不解析表格，
 * 与其返回一句「按附表 4 执行」，不如明确提示需要查表并给出编号。
 */
/**
 * 渲染条号：国家标准是 5.5.2，地方文件是 第9条。
 * 已经是「第X条」形式时不再套一层，否则会显示成「第第9条条」。
 */
function clauseLabel(no) {
  const s = String(no || '');
  return /^第.+条$/.test(s) ? s : `第 ${s} 条`;
}

function tableTag(hit) {
  if (!hit || !hit.needs_table) return '';
  const refs = hit.annex_refs ? String(hit.annex_refs).split(',').filter(Boolean) : [];
  const label = refs.length ? `需查附表 ${refs.join('、')}` : '需人工查表';
  return `<span class="table-tag" title="正文只写「按附表执行」，具体数值需查阅附表">${esc(label)}</span>`;
}

function mandatoryTag(hit) {
  if (!hit || !hit.is_mandatory) return '';
  return '<span class="mand-tag" title="强制性条文，必须严格执行">强条</span>';
}

function relevanceTag(hit) {
  const rel = hit.project_relevance;
  if (!rel) return '';
  const cls = {
    same: 'rel-same',
    category: 'rel-category',
    general: 'rel-general',
    unrelated: 'rel-unrelated',
  }[rel.level] || 'rel-general';
  // 只对「明确相关」与「部分相关」显示标签；通用条文不打扰用户
  if (rel.level === 'general') return '';
  return `<span class="rel-tag ${cls}" title="${esc(rel.label)}">${esc(rel.label)}</span>`;
}

/**
 * 按规范层级分组渲染结果。
 *
 * 为什么分组
 * ----------
 * 同一问题常被多层级规定：国家标准给方法，地方文件给具体数值。
 * 平铺在一起时用户分不清哪条是必须执行的国标、哪条是地方细化。
 * 按「国家 → 行业 → 地方」分组，一眼能看出层级结构。
 *
 * 为什么不做「地方更严」判定
 * --------------------------
 * 判断哪条更严需要解析附表里的数值做比较。系统不读表格，
 * 硬判会给错结论。分组只是把层级摆清楚，严不严交给用户。
 */
const LEVEL_ORDER = [
  ['国家', '国家标准'],
  ['行业', '行业标准'],
  ['地方', '地方文件'],
];

function renderResults() {
  const box = $('results');
  if (!state.hits.length) {
    box.innerHTML = `<div class="empty-hint big">
      未检索到可支撑结论的条文<br>
      <span style="font-size:11.5px">这不代表「没有规定」，通常是相关规范正文尚未入库</span>
    </div>`;
    return;
  }

  // 按层级分组，保持各组内原有的相关度顺序
  const groups = new Map();
  state.hits.forEach((h, i) => {
    const lv = h.level || '国家';
    if (!groups.has(lv)) groups.set(lv, []);
    groups.get(lv).push({ hit: h, idx: i });
  });

  const order = LEVEL_ORDER.map(([k]) => k)
    .concat([...groups.keys()].filter((k) => !LEVEL_ORDER.some(([n]) => n === k)));

  let html = '';
  order.forEach((lv) => {
    const items = groups.get(lv);
    if (!items || !items.length) return;
    const label = (LEVEL_ORDER.find(([k]) => k === lv) || [lv, lv])[1];
    html += `<div class="level-group">
      <div class="level-head level-${lv}">
        <span class="level-tag">${esc(label)}</span>
        <span class="level-count">${items.length} 条</span>
      </div>`;
    items.forEach(({ hit: h, idx: i }) => {
      html += `
      <div class="result-card${inCompare(h) ? ' compared' : ''}" data-idx="${i}">
        <div class="result-head">
          <span class="clause-no">${clauseLabel(h.clause_no)}</span>
          ${mandatoryTag(h)}
          ${tableTag(h)}
          ${h.title ? `<span class="result-title">${esc(h.title)}</span>` : ''}
          ${relevanceTag(h)}
          <button class="btn-pageview" data-pv="${i}"
                  title="打开原件第 ${h.page} 页并高亮本条">
            📄 原页 ${h.page}
          </button>
        </div>
        <div class="result-text clamp3" data-text="${i}">${esc(h.text)}</div>
      ${h.text && h.text.length > 90 ? `<button class="text-toggle" data-toggle="${i}">展开全文</button>` : ''}
        <div class="result-foot">
          <span class="result-src">${esc(sourceLabel(h))}</span>
          <button class="cmp-btn" data-cmp="${i}">${inCompare(h) ? '已在对照' : '加入对照'}</button>
        </div>
        <div class="result-explain">排序依据：<b>${esc(h.explain)}</b></div>
      </div>`;
    });
    html += '</div>';
  });

  box.innerHTML = html;

  // 展开/收起正文：列表默认只显示 3 行，避免长条文把一屏占满
  box.querySelectorAll('.text-toggle').forEach((btn) => {
    btn.addEventListener('click', (ev) => {
      ev.stopPropagation();          // 不要触发卡片选中
      const idx = btn.dataset.toggle;
      const txt = box.querySelector(`.result-text[data-text="${idx}"]`);
      if (!txt) return;
      const clamped = txt.classList.toggle('clamp3');
      btn.textContent = clamped ? '展开全文' : '收起';
    });
  });

  box.querySelectorAll('.result-card').forEach((card) => {
    card.addEventListener('click', (ev) => {
      if (ev.target.closest('.cmp-btn')) return;   // 点对照不该顺手切换单条视图
      box.querySelectorAll('.result-card').forEach((c) => c.classList.remove('active'));
      card.classList.add('active');
      state.refTrail = [];
      state.selectedHit = state.hits[+card.dataset.idx];
      renderDetail(state.selectedHit);
    });
  });
  box.querySelectorAll('.cmp-btn').forEach((btn) => {
    btn.addEventListener('click', () => toggleCompare(state.hits[+btn.dataset.cmp]));
  });

  // 原页核对：点按钮直接打开该条所在原件页，条文位置高亮
  box.querySelectorAll('.btn-pageview').forEach((btn) => {
    btn.addEventListener('click', (ev) => {
      ev.stopPropagation();          // 不要顺手切换单条视图
      openPageView(state.hits[+btn.dataset.pv]);
    });
  });
}

function renderVerdict(j) {
  const box = $('verdictBox');
  box.className = 'verdict ' + VERDICT_CLASS[j.verdict];
  $('verdictBadge').textContent = VERDICT_LABEL[j.verdict];
  $('verdictText').textContent = j.message;

  const actions = j.next_actions || [];
  $('nextActions').innerHTML = actions.length
    ? actions.map((a, i) => {
        // 「补充条件：XXX」这类待办做成可点击，点一下直接滚到对应下拉框
        const m = /^补充条件[:：](.+)$/.exec(a);
        if (m) {
          const label = m[1].trim();
          return `<li class="action-link" data-jump="${esc(label)}">
                    ${esc(a)} <span class="jump-hint">点此定位 →</span>
                  </li>`;
        }
        return `<li>${esc(a)}</li>`;
      }).join('')
    : '';

  // 绑定跳转：滚动到条件区并把焦点放到对应下拉框
  $('nextActions').querySelectorAll('[data-jump]').forEach((li) => {
    li.addEventListener('click', () => focusCondition(li.dataset.jump));
  });

  // 判定为 partial 时，自动把条件区滚进视野 ——
  // 实测问题：条件区在中栏顶部，结果列表一长就把它挤出屏幕，
  // 用户看到「缺少 4 项判定条件」却找不到在哪补。
  if (j.verdict === 'partial' && !$('conditionsPanel').classList.contains('hidden')) {
    $('conditionsPanel').scrollIntoView({ behavior: 'smooth', block: 'center' });
    $('conditionsPanel').classList.add('highlight');
    setTimeout(() => $('conditionsPanel').classList.remove('highlight'), 1600);
  }
}

/** 按字段名找到条件输入框，滚动并聚焦。 */
async function focusCondition(label) {
  // 条件区可能还没渲染（例如刚逐条判定完，或页面是旧状态）。
  // 此时按当前问题重新识别条件域，而不是直接提示「无需补充」——
  // 实测问题：用户点「点此定位」却收到「未归入条件域」的提示，
  // 而判定框明明写着缺少 4 项，前后矛盾。
  if (!state.currentDomain) {
    const q = $('query').value.trim() || $('questionList').value.trim();
    if (q) {
      const domain = await detectDomain(q);
      if (domain) {
        state.currentDomain = domain;
        renderConditions();
      }
    }
  }

  const panel = $('conditionsPanel');
  if (!panel || panel.classList.contains('hidden')) {
    toast('当前问题未归入条件域，无需补充条件');
    return;
  }
  panel.scrollIntoView({ behavior: 'smooth', block: 'center' });
  const fields = panel.querySelectorAll('.field');
  for (const f of fields) {
    const lab = f.querySelector('label');
    if (lab && lab.textContent.includes(label)) {
      const input = f.querySelector('select, input');
      if (input) {
        input.classList.add('flash');
        setTimeout(() => input.classList.remove('flash'), 1500);
        input.focus();
      }
      return;
    }
  }
  // 字段没找到时至少把条件区滚进来，别让用户一无所获
  panel.classList.add('highlight');
  setTimeout(() => panel.classList.remove('highlight'), 1600);
}

/* ------------------------------ 条文对照 ------------------------------ */

/** 出处标签：优先「编号《名称》」，缺字段时退回内部 id，不至于显示空白。 */
function sourceLabel(hit) {
  const code = hit.standard_code || '';
  const name = hit.standard_name || '';
  if (code && name) return `${code}《${name}》`;
  return code || name || hit.standard_id || '';
}

function inCompare(hit) {
  return state.compare.some((h) => h.doc_id === hit.doc_id);
}

function toggleCompare(hit) {
  const idx = state.compare.findIndex((h) => h.doc_id === hit.doc_id);
  if (idx >= 0) {
    state.compare.splice(idx, 1);
  } else {
    if (state.compare.length >= COMPARE_MAX) {
      toast(`最多同时对照 ${COMPARE_MAX} 条，先移出再添加`);
      return;
    }
    state.compare.push(hit);
    // 加到第二条才自动切到对照视图：只有一条时切过去反而像界面跳走
    if (state.compare.length >= 2) switchRightView('compare');
  }
  renderCompare();
  renderResults();
}

function switchRightView(view) {
  state.rightView = view;
  $('tabSingle').classList.toggle('active', view === 'single');
  $('tabCompare').classList.toggle('active', view === 'compare');
  $('clauseDetail').classList.toggle('hidden', view !== 'single');
  $('clauseCompare').classList.toggle('hidden', view !== 'compare');
}

function renderCompare() {
  $('cmpCount').textContent = state.compare.length;
  $('btnCmpClear').classList.toggle('hidden', !state.compare.length);

  const box = $('clauseCompare');
  if (!state.compare.length) {
    box.innerHTML = '<div class="empty-hint">从左侧结果点「加入对照」，可同时看 2—3 条</div>';
    return;
  }
  box.innerHTML = `
    <div class="cmp-note">同一事项在不同规范里可能各有一条规定，逐条核对再取更严者。</div>
    <div class="cmp-cols" style="--cmp-n:${state.compare.length}">
      ${state.compare.map((h, i) => `
        <div class="cmp-col">
          <div class="cmp-col-head">
            <span class="cmp-std">${esc(sourceLabel(h))}</span>
            <button class="cmp-del" data-rm="${i}" title="移出对照">×</button>
          </div>
          <div class="cmp-clause">第 ${esc(h.clause_no)} 条 · 原页 ${h.page}</div>
          ${h.title ? `<div class="cmp-title">${esc(h.title)}</div>` : ''}
          <div class="cmp-text">${esc(h.text)}</div>
          ${(Array.isArray(h.annex) && h.annex.length)
            ? `<div class="cmp-annex">${h.annex.map(esc).join('<br>')}</div>` : ''}
        </div>`).join('')}
    </div>`;
  box.querySelectorAll('.cmp-del').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.compare.splice(+btn.dataset.rm, 1);
      renderCompare();
      renderResults();
    });
  });
}

/* ------------------------------ 条文详情 ------------------------------ */
/**
 * 把条文正文里的引用渲染成可点击链接。
 *
 * 为什么要这么做
 * --------------
 * 真实规范大量互相引用（「应符合本规范第 2.6.1 条」「应符合《采光标准》GB 50033」）。
 * 纸质规范要来回翻页，做到第三四次就烦了。做成链接可以「顺藤摸瓜」看完整链路。
 *
 * 关键点：能跳的才做成链接，不能跳的显示为「未收录」标签。
 * 做成可点却点了没反应，比不做链接更糟。
 */
function renderTextWithRefs(text, refs) {
  if (!refs || !refs.count) return esc(text);

  // 收集所有可定位引用（带原文位置），按起点排序后拼装
  const items = [];
  (refs.internal || []).forEach((r) => items.push({ ...r, kind: 'internal' }));
  (refs.external || []).forEach((r) => items.push({ ...r, kind: 'external' }));
  items.sort((a, b) => a.start - b.start);

  let out = '';
  let cursor = 0;
  items.forEach((r, idx) => {
    if (r.start < cursor) return;          // 重叠的跳过
    out += esc(text.slice(cursor, r.start));
    if (r.resolved) {
      out += `<a href="#" class="clause-ref" data-ref="${idx}"
                title="${r.kind === 'internal' ? '跳转到第 ' + esc(r.target) + ' 条' : '查看 ' + esc(r.label)}"
              >${esc(r.raw)}</a>`;
    } else {
      out += `<span class="clause-ref-missing" title="${esc(r.reason || '')}"
              >${esc(r.raw)}<span class="ref-tag">未收录</span></span>`;
    }
    cursor = Math.max(cursor, r.end || 0);
  });
  out += esc(text.slice(cursor));

  // 绑定跳转
  setTimeout(() => {
    document.querySelectorAll('#clauseDetail .clause-ref').forEach((a) => {
      a.addEventListener('click', (ev) => {
        ev.preventDefault();
        const r = items[+a.dataset.ref];
        if (!r) return;
        if (r.kind === 'internal') {
          jumpToClause(state.selectedHit.standard_id, r.target);
        } else {
          jumpToStandardClause(r.standard_id, '');
        }
      });
    });
  }, 0);

  return out;
}

/** 跳到同一本书的另一条（内部引用）。 */
/**
 * 跳转到某条条文。
 *
 * 失败时的处理很关键
 * ------------------
 * 早期版本失败只弹一个 toast，右栏原封不动。用户看到「上一条还停在原位」，
 * 会以为点击没生效，分不清是没收录还是程序坏了。
 * 实测反馈正是「查下一条如果不存在，上一条的结果还在原位」。
 *
 * 现在的做法：
 *   1. 请求前先标记「跳转中」，让用户知道点到了
 *   2. 失败时把面板换成明确的「未收录」提示，而不是留着旧内容
 *   3. 提供「返回上一条」按钮，不是死路
 */
async function jumpToClause(standardId, clauseNo, options = {}) {
  const panel = $('clauseDetail');
  const prevHit = state.selectedHit;
  const prevTrail = state.refTrail.slice();

  panel.classList.add('loading');
  const noEl = panel.querySelector('.detail-no');
  if (noEl) noEl.textContent = `跳转中…（第 ${clauseNo} 条）`;

  try {
    const row = await api(
      `/api/clause?standard_id=${encodeURIComponent(standardId)}&clause_no=${encodeURIComponent(clauseNo)}`
    );
    if (!options.silent) {
      state.refTrail.push({ standardId, clauseNo });
    }
    state.selectedHit = { ...row, references: null };
    panel.classList.remove('loading');
    renderDetail(state.selectedHit);
    renderTrail();
    if (!options.silent) toast(`已跳转到第 ${clauseNo} 条`);
    return true;
  } catch (e) {
    panel.classList.remove('loading');
    renderJumpFailed(standardId, clauseNo, prevHit, prevTrail);
    return false;
  }
}

async function jumpToClauseSilent(standardId, clauseNo) {
  await jumpToClause(standardId, clauseNo, { silent: true });
}

/**
 * 跳转失败时的面板内容。
 *
 * 不保留旧条文：留着会让用户误以为已经跳过去了。
 * 同时给「返回」路径，避免卡死在错误页。
 */
function renderJumpFailed(standardId, clauseNo, prevHit, prevTrail) {
  const panel = $('clauseDetail');
  const labels = state.standardLabels || {};
  const label = labels[standardId] || {};
  const bookName = label.code
    ? `${label.code}《${label.name}》`
    : (prevHit && prevHit.standard_id === standardId
        ? sourceLabel(prevHit)
        : standardId);

  state.refTrail = prevTrail;

  panel.innerHTML = `
    <div class="jump-failed">
      <div class="jump-failed-icon">✕</div>
      <div class="jump-failed-title">未收录第 ${esc(clauseNo)} 条</div>
      <div class="jump-failed-book">${esc(bookName)}</div>
      <p class="jump-failed-hint">
        该条号在本系统中没有对应条文。可能这本书导入的是节选，
        或原文条号与此处引用写法不一致。
      </p>
      ${prevHit ? `<button class="btn btn-primary btn-sm" id="btnJumpBack">
        返回第 ${esc(prevHit.clause_no)} 条
      </button>` : ''}
    </div>
  `;

  const back = $('btnJumpBack');
  if (back && prevHit) {
    back.addEventListener('click', () => {
      state.selectedHit = prevHit;
      state.refTrail = prevTrail;
      renderDetail(prevHit);
      renderTrail();
    });
  }
  renderTrail();
  toast(`第 ${clauseNo} 条未收录`);
}

/**
 * 跳转到外部规范里的某条。
 *
 * 引用通常只写书名不写条号（「应符合《采光标准》GB 50033 的规定」），
 * 所以这里的主要职责是：书在库里就提示去规范库看，书不在就说明缺哪本。
 */
async function jumpToStandardClause(standardId, clauseNo) {
  if (!standardId) { toast('该规范尚未入库'); return; }
  if (!clauseNo) {
    const labels = state.standardLabels || {};
    const l = labels[standardId] || {};
    toast(l.code
      ? `${l.code}《${l.name}》已入库，可在「规范库」查看；本条未指明具体条号`
      : '该规范已入库；本条未指明具体条号');
    return;
  }
  await jumpToClause(standardId, clauseNo);
}

/** 渲染引用链路面包屑。 */
function renderTrail() {
  const box = $('refTrail');
  if (!box) return;
  if (!state.refTrail.length) {
    box.classList.add('hidden');
    box.innerHTML = '';
    return;
  }
  box.classList.remove('hidden');
  box.innerHTML = `
    <span class="trail-label">引用链路</span>
    <a href="#" class="trail-back" id="trailBack">← 返回</a>
    <span class="trail-count">${state.refTrail.length} 层</span>
  `;
  $('trailBack').addEventListener('click', (ev) => {
    ev.preventDefault();
    state.refTrail.pop();
    if (state.refTrail.length) {
      const last = state.refTrail[state.refTrail.length - 1];
      jumpToClauseSilent(last.standardId, last.clauseNo);
    } else if (state.hits.length) {
      renderResults();
      state.selectedHit = state.hits[0];
      renderDetail(state.selectedHit);
    }
  });
}

/**
 * 放大阅读：把当前条文显示到居中浮层。
 *
 * 为什么要这个
 * ------------
 * 右栏固定宽度，遇到地方文件第 20 条这种整页条文时，
 * 要在一列窄框里来回滚动，读起来很累。
 * 放大后字号变大、行距放宽、可用宽度接近整屏。
 *
 * 不做成新窗口：浮层保留上下文，Esc 即可回到原位置。
 */
function openReader(hit) {
  if (!hit) return;
  const overlay = $('readerOverlay');
  const body = $('readerBody');
  const annex = Array.isArray(hit.annex) ? hit.annex : (hit.annex ? [hit.annex] : []);

  body.innerHTML = `
    <div><span class="detail-no">${clauseLabel(hit.clause_no)}</span>
    ${mandatoryTag(hit)} ${tableTag(hit)}</div>
    ${hit.title ? `<div class="detail-title" style="margin:10px 0">${esc(hit.title)}</div>` : ''}
    <div class="detail-text">${renderTextWithRefs(hit.text, hit.references)}</div>
    ${renderTables(hit)}
    ${renderRefSummary(hit.references)}
    ${annex.length ? `
      <div class="detail-annex" style="margin-top:18px">
        <div class="detail-annex-label">附注说明</div>
        ${annex.map(esc).join('\n')}
      </div>` : ''}
    <div class="detail-source" style="margin-top:18px">
      <span>出处：</span>
      <span><b>${esc(sourceLabel(hit))}</b> · 第 ${hit.page} 页</span>
    </div>
  `;
  overlay.classList.remove('hidden');
}

function closeReader() {
  $('readerOverlay').classList.add('hidden');
}

/**
 * 渲染条文附带的表格。
 *
 * 为什么要判断乱码
 * ----------------
 * 这批规范 PDF 是 OCR 转制版，表格识别质量差异极大：
 *   第 6.8.10 条「楼梯踏步最小宽度和最大高度」—— 干净可读
 *   第 3.2.1 条「设计使用年限分类」—— 表头全是 "设ìt侦川"I:ôl lj.!"
 *
 * 把乱码当表格渲染，用户会以为系统识别失误；比不渲染更糟。
 * 所以乱码表降级为「需人工查表 + 页码」，与系统一贯的
 * 「读不到就说读不到」保持一致。
 */
function renderTables(hit) {
  const tables = hit && Array.isArray(hit.tables) ? hit.tables : [];
  if (!tables.length) return '';

  const parts = tables.map((t, idx) => {
    const title = t.title ? esc(String(t.title).trim()) : `表 ${idx + 1}`;
    const ref = t.ref ? ` · 表 ${esc(t.ref)}` : '';
    const page = t.page ? ` · 第 ${t.page} 页` : '';

    // 乱码或格子太少：不渲染，改为提示人工查表
    if (t.garbled || t.usable === false) {
      // 说明具体原因，而不是笼统说「质量不足」——
      // 用户看到「数字识别错误」才知道该怎么核对。
      const why = t.bad_reason
        ? esc(t.bad_reason)
        : '表格由扫描件识别，内容可能不准确';
      return `<div class="tbl-fallback">
        <div class="tbl-fallback-head">${title}${ref}${page}</div>
        <div class="tbl-fallback-body">
          该表格存在 OCR 识别问题（${why}），
          直接展示可能误导。请对照原规范第 ${t.page || '?'} 页核对。
        </div>
      </div>`;
    }

    const header = (t.header || []).filter((c) => String(c).trim());
    const rows = t.rows || [];
    const cols = Math.max(header.length, ...rows.map((r) => r.length), 1);

    let thead = '';
    if (header.length) {
      thead = `<thead><tr>${Array.from({ length: cols }, (_, i) =>
        `<th>${esc(String(header[i] == null ? '' : header[i]))}</th>`).join('')}</tr></thead>`;
    }
    const tbody = rows.map((r) =>
      `<tr>${Array.from({ length: cols }, (_, i) =>
        `<td>${esc(String(r[i] == null ? '' : r[i]))}</td>`).join('')}</tr>`).join('');

    return `<div class="tbl-block">
      <div class="tbl-title">${title}${ref}${page}</div>
      <div class="tbl-wrap"><table class="clause-table">${thead}<tbody>${tbody}</tbody></table></div>
    </div>`;
  });

  return `<div class="detail-tables">${parts.join('')}</div>`;
}

function renderDetail(hit) {
  const box = $('clauseDetail');
  if (!hit) {
    box.innerHTML = '<div class="empty-hint">从左侧结果选择条文</div>';
    $('btnAddItem').disabled = true;
    $('btnExpand').disabled = true;
    renderTrail();
    return;
  }
  const annex = Array.isArray(hit.annex) ? hit.annex : (hit.annex ? [hit.annex] : []);
  $('btnAddItem').disabled = false;
  $('btnExpand').disabled = false;
  const refs = hit.references;
  box.innerHTML = `
    <span class="detail-no">${clauseLabel(hit.clause_no)}</span>
    ${mandatoryTag(hit)}
    ${tableTag(hit)}
    ${hit.title ? `<div class="detail-title">${esc(hit.title)}</div>` : ''}
    <div class="detail-text">${renderTextWithRefs(hit.text, refs)}</div>
    ${renderTables(hit)}
    ${renderRefSummary(refs)}
    ${annex.length ? `
      <div class="detail-annex">
        <div class="detail-annex-label">附注说明</div>
        ${annex.map(esc).join('\n')}
      </div>` : ''}
    <div class="detail-source">
      <span>出处：</span>
      <span><b>${esc(sourceLabel(hit))}</b> · 第 ${hit.page} 页</span>
    </div>
  `;
}

/** 引用小结：把无法内联显示的表/附录单列出来。 */
function renderRefSummary(refs) {
  if (!refs || !refs.count) return '';
  const parts = [];
  if (refs.tables && refs.tables.length) {
    parts.push(`引用的表：${refs.tables.map((t) => esc(t.raw)).join('、')}`);
  }
  if (refs.appendix && refs.appendix.length) {
    parts.push(`引用的附录：${refs.appendix.map((a) => esc(a.raw)).join('、')}`);
  }
  if (!parts.length) return '';
  return `<div class="detail-refs">${parts.join('　')}</div>`;
}

/* ------------------------------ 核查清单 ------------------------------ */

/** 导出 Word / PDF 报告。服务端组装数据与排版，前端只负责触发下载。 */
async function exportReport(format) {
  if (!state.project) { toast('请先选择项目'); return; }
  if (!state.items.length) { toast('清单为空'); return; }
  const btn = $(format === 'docx' ? 'btnExportDocx' : 'btnExportPdf');
  btn.disabled = true;
  try {
    const res = await fetch(`/api/projects/${state.project.id}/report?format=${format}`);
    if (!res.ok) {
      let detail = res.statusText;
      try { detail = (await res.json()).detail || detail; } catch (_) {}
      throw new Error(detail);
    }
    const blob = await res.blob();
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `核查清单-${state.project.name || '项目'}.${format}`;
    a.click();
    URL.revokeObjectURL(a.href);
    toast(`已导出 ${format.toUpperCase()} 报告`);
  } catch (e) {
    toast('导出失败：' + e.message);
  } finally {
    btn.disabled = false;
  }
}

function renderChecklist() {
  const ul = $('checklist');
  $('itemCount').textContent = state.items.length;
  if (!state.items.length) {
    ul.innerHTML = '<li class="empty-hint">尚无核查条目</li>';
    return;
  }
  ul.innerHTML = state.items.map((it) => `
    <li data-id="${it.id}">
      <button class="ci-del" data-del="${it.id}" title="删除">×</button>
      <div class="ci-q">${esc(it.question)}</div>
      <div class="ci-meta">
        <span class="pill ${VERDICT_CLASS[it.verdict] || ''}">${VERDICT_LABEL[it.verdict] || it.verdict}</span>
        ${it.clause_no ? `<span>第 ${esc(it.clause_no)} 条</span>` : ''}
        ${it.page ? `<span>p${it.page}</span>` : ''}
      </div>
    </li>
  `).join('');

  ul.querySelectorAll('[data-del]').forEach((btn) => {
    btn.addEventListener('click', async (ev) => {
      ev.stopPropagation();
      await api(`/api/items/${btn.dataset.del}`, { method: 'DELETE' });
      await refreshItems();
      toast('已删除');
    });
  });
}

async function refreshItems() {
  if (!state.project) return;
  state.items = (await api(`/api/projects/${state.project.id}/items`)).items;
  state.project.item_count = state.items.length;
  renderChecklist();
  renderProject();
}

/* ------------------------------ 项目弹窗 ------------------------------ */
function openProjectModal(project) {
  state.editingProjectId = project?.id || null;
  $('projectModalTitle').textContent = project ? '编辑项目' : '新建设计项目';

  // 编辑时回填已有值；新建时清空
  const v = (key) => (project && project[key] != null ? project[key] : '');
  $('npName').value = v('name');
  $('npCode').value = v('code');
  $('npCity').value = v('city');
  $('npType').value = v('building_type');
  $('npStage').value = v('design_stage');
  $('npHeight').value = v('height_m');
  $('npFloors').value = v('floors');
  $('npFire').value = v('fire_rating');
  $('npSprinkler').value = v('sprinkler');

  $('modal').classList.remove('hidden');
}

async function addCurrentItem() {
  if (!state.project) { toast('请先选择或新建项目'); return; }
  if (!state.selectedHit) { toast('请先选择条文'); return; }
  const h = state.selectedHit;
  await api(`/api/projects/${state.project.id}/items`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      question: $('query').value.trim() || `第 ${h.clause_no} 条`,
      domain_key: state.currentDomain?.domain || '',
      verdict: state.judgment?.verdict || 'answered',
      clause_id: h.doc_id,
      clause_no: h.clause_no,
      standard_name: h.standard_name || h.standard_id,
      page: h.page,
      snippet: (h.text || '').slice(0, 300),
    }),
  });
  await refreshItems();
  toast('已加入核查清单');
}

/* ------------------------------ 逐条判定 ------------------------------ */
async function askList() {
  const raw = $('questionList').value.trim();
  if (!raw) { toast('请输入待核对的问题'); return; }
  const questions = raw.split('\n').map((s) => s.trim()).filter(Boolean);
  if (!questions.length) return;

  // 逐条判定同样需要初始化条件域。
  // 实测缺陷：此路径原先完全没调用 detectDomain，导致判定框提示
  // 「缺少 4 项判定条件」，但条件区根本没渲染出来，用户无处可补。
  // 这里用第一个问题识别条件域 —— 一批问题通常属于同一类。
  // 与 doSearch 同理：换一批问题就换条件域，先重置再按新问题识别。
  // 否则上一批的采光域会残留到这一批的保温问题。
  state.currentDomain = null;
  state.conditions = {};
  $('conditionsPanel').classList.add('hidden');
  const domain = await detectDomain(questions[0]);
  if (domain) {
    state.currentDomain = domain;
    renderConditions();
  }
  
  let done = 0;
  let added = 0;
  let updated = 0;
  for (const q of questions) {
    try {
      const data = await api('/api/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          question: q,
          conditions: state.conditions,
          // 与搜索框一致取 10 条：判定框写「已检索到 N 条」，
          // N 必须反映真实命中数，不能因为 top_k=1 让它变成恒定的 1。
          top_k: 10,
          // 传 project_id 以便后端标注条件来源；persist=false 表示
          // 批量预判不写清单，只有判定为 answered 的才由下方显式归档。
          project_id: state.project?.id || null,
          persist: false,
        }),
      });
      state.judgment = data.judgment;
      // 用后端返回的条件域渲染条件区（权威来源）。
      // 仅当条件域与当前不同才重渲染 —— 否则循环每轮都重建 DOM，
      // 会把用户填好的值冲掉。
      if (data.domain && data.domain.key !== state.currentDomain?.domain) {
        state.currentDomain = {
          domain: data.domain.key,
          domain_name: data.domain.name,
          description: data.domain.description,
          fields: data.domain.fields,
        };
        renderConditions();
      }
      renderVerdict(data.judgment);
      renderCoverage(data.coverage);
      // 命中为空时必须显式清空，不能沿用上一次的结果。
      //
      // 实测缺陷：这里原先只有 if (data.hits?.length)，没有 else。
      // 于是问「太暗」（库内无对应条文）时，判定框写「未检索到条文」，
      // 下方却还列着上一次查询的两条条文 —— 同一屏幕自相矛盾，
      // 用户无法判断到底有没有找到。
      if (!data.hits?.length) {
        state.hits = [];
        state.selectedHit = null;
        renderResults();
        renderDetail(null);
        state.refTrail = [];
        renderTrail();
      } else {
        state.hits = data.hits;
        renderResults();
        state.selectedHit = data.hits[0];
        renderDetail(data.hits[0]);

        // 批量判定后，把「可给出结论」的条目自动归档到项目清单，
        // 待补条件与缺口留给用户补全后再归档，避免清单被半成品占满。
        if (state.project && data.judgment.verdict === 'answered') {
          const h = data.hits[0];
          const res = await api(`/api/projects/${state.project.id}/items`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              question: q,
              domain_key: state.currentDomain?.domain || '',
              verdict: data.judgment.verdict,
              clause_id: h.doc_id,
              clause_no: h.clause_no,
              standard_name: h.standard_name || h.standard_id,
              page: h.page,
              snippet: (h.text || '').slice(0, 300),
            }),
          });
          added++;
          if (res && res.updated) updated++;
        }
      }
      done++;
    } catch (e) {
      toast(`「${q}」判定失败：${e.message}`);
    }
  }
  if (state.project) await refreshItems();
  toast(`已判定 ${done} 个问题`
    + (added - updated > 0 ? `，新增 ${added - updated} 条` : '')
    + (updated > 0 ? `，更新 ${updated} 条已有记录` : ''));
  loadOverview();
  renderChecklist();
}

/* ------------------------------ 规范库 ------------------------------ */
async function loadStandards() {
  const data = await api('/api/standards');
  $('stdTable').innerHTML = data.items.map((s) => `
    <tr>
      <td style="font-variant-numeric:tabular-nums">${esc(s.code)}</td>
      <td>${esc(s.name)}</td>
      <td>${esc(s.level)}</td>
      <td><span class="status ${s.content_status}">${
        s.content_status === 'ready' ? '可检索' : '仅题录'
      }</span></td>
      <td>${s.clause_count}</td>
      <td>${s.page_count}</td>
      <td><button class="btn btn-ghost btn-sm" data-del="${s.id}">删除</button></td>
    </tr>
  `).join('') || '<tr><td colspan="7" class="empty-hint">尚无规范</td></tr>';

  $('stdTable').querySelectorAll('[data-del]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      if (!confirm('删除该规范及其全部条文？')) return;
      await api(`/api/standards/${btn.dataset.del}`, { method: 'DELETE' });
      await loadStandards();
      loadOverview();
      toast('已删除');
    });
  });

  const ready = data.items.filter((s) => s.content_status === 'ready');
  $('scopeInfo').textContent =
    ready.length ? `检索范围：${ready.length} 部规范` : '检索范围：暂无可用正文';
}

/* ------------------------------ 缺口 ------------------------------ */
async function loadGaps() {
  const data = await api('/api/gaps');
  $('gapList').innerHTML = data.items.map((g) => `
    <li>
      <div class="gap-q">${esc(g.question)}</div>
      <div class="gap-hint">${esc(g.hint || '')}</div>
    </li>
  `).join('') || '<li class="empty-hint">暂无缺口记录</li>';
}

/* ------------------------------ 事件绑定 ------------------------------ */
function bindEvents() {
  // 标签切换
  $('tabs').querySelectorAll('.tab').forEach((tab) => {
    tab.addEventListener('click', () => {
      $('tabs').querySelectorAll('.tab').forEach((t) => t.classList.remove('active'));
      tab.classList.add('active');
      ['workbench', 'library', 'gaps'].forEach((v) => {
        const el = $('view-' + v);
        el.classList.toggle('hidden', v !== tab.dataset.view);
      });
      if (tab.dataset.view === 'library') loadStandards();
      if (tab.dataset.view === 'gaps') loadGaps();
    });
  });

  // 项目
  $('projectSelect').addEventListener('change', (e) => selectProject(e.target.value));
  $('btnNewProject').addEventListener('click', () => openProjectModal(null));
  $('btnEditProject').addEventListener('click', () => {
    if (state.project) openProjectModal(state.project);
  });
  $('btnCancelProject').addEventListener('click', () => $('modal').classList.add('hidden'));
  $('btnSaveProject').addEventListener('click', async () => {
    const name = $('npName').value.trim();
    if (!name) { toast('请填写项目名称'); return; }
    const payload = {
      name,
      code: $('npCode').value.trim(),
      city: $('npCity').value.trim(),
      building_type: $('npType').value,
      design_stage: $('npStage').value,
      height_m: $('npHeight').value ? +$('npHeight').value : null,
      floors: $('npFloors').value ? +$('npFloors').value : null,
      fire_rating: $('npFire').value,
      sprinkler: $('npSprinkler').value,
    };
    try {
      if (state.editingProjectId) {
        await api(`/api/projects/${state.editingProjectId}`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        $('modal').classList.add('hidden');
        await selectProject(state.editingProjectId);
        toast('项目已更新');
      } else {
        const p = await api('/api/projects', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        $('modal').classList.add('hidden');
        await loadProjects();
        await selectProject(p.id);
        $('projectSelect').value = p.id;
        toast('项目已创建');
      }
      state.editingProjectId = null;
      loadOverview();
    } catch (e) { toast('保存失败：' + e.message); }
  });

  // 检索
  $('btnSearch').addEventListener('click', doSearch);
  $('query').addEventListener('keydown', (e) => { if (e.key === 'Enter') doSearch(); });

  // 右栏视图切换
  $('tabSingle').addEventListener('click', () => switchRightView('single'));
  $('tabCompare').addEventListener('click', () => switchRightView('compare'));
  $('btnCmpClear').addEventListener('click', () => {
    state.compare = [];
    renderCompare();
    renderResults();
    switchRightView('single');
  });

  // 查询理解：提取词要用户确认后才参与检索
  $('btnKeywords').addEventListener('click', extractKeywords);
  $('btnKwApply').addEventListener('click', doSearch);
  $('btnKwClear').addEventListener('click', clearKeywords);
  $('kwAdd').addEventListener('keydown', (e) => {
    if (e.key !== 'Enter') return;
    const term = e.target.value.trim();
    e.target.value = '';
    if (!term || kwTerms().includes(term)) return;
    state.keywords.push({ term, source: '用户补充' });
    renderKeywords();
  });
  // 改了问题，旧提取词已不对应，清掉以免误用
  $('query').addEventListener('input', clearKeywords);
  $('btnAskList').addEventListener('click', askList);
  $('btnAddItem').addEventListener('click', addCurrentItem);

  // 条件区折叠：填完条件后收起，给结果列表腾出纵向空间
  $('btnCondToggle').addEventListener('click', () => {
    const panel = $('conditionsPanel');
    const collapsed = panel.classList.toggle('collapsed');
    $('btnCondToggle').textContent = collapsed ? '展开' : '收起';
  });

  // 放大阅读：长条文在窄栏里滚动累，浮层可接近整屏查看
  $('btnExpand').addEventListener('click', () => {
    if (state.selectedHit) openReader(state.selectedHit);
  });
  $('btnReaderClose').addEventListener('click', closeReader);
  $('readerOverlay').addEventListener('click', (ev) => {
    // 点遮罩关闭，点面板内部不关
    if (ev.target === $('readerOverlay')) closeReader();
  });
  document.addEventListener('keydown', (ev) => {
    if (ev.key !== 'Escape') return;
    // 浮层按「最上层先关」的顺序处理，避免一次 Esc 关掉两个
    if (!$('pageviewOverlay').classList.contains('hidden')) {
      closePageView();
      return;
    }
    closeReader();
  });

  // 条件预设
  $('btnSavePreset').addEventListener('click', async () => {
    if (!state.currentDomain) return;
    const name = prompt('预设名称（如：办公楼标准条件）');
    if (!name) return;
    await api('/api/presets', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name,
        domain_key: state.currentDomain.domain,
        conditions: state.conditions,
      }),
    });
    await loadPresets();
    toast('预设已保存');
  });

  // 导出核查清单
  $('btnExport').addEventListener('click', () => {
    if (!state.items.length) { toast('清单为空'); return; }
    const lines = [`# 核查清单 — ${state.project?.name || ''}`, ''];
    state.items.forEach((it, i) => {
      lines.push(`${i + 1}. ${it.question}`);
      lines.push(`   判定：${VERDICT_LABEL[it.verdict] || it.verdict}`);
      if (it.clause_no) lines.push(`   依据：第 ${it.clause_no} 条（原页 ${it.page}）`);
      if (it.snippet) lines.push(`   条文：${it.snippet}`);
      lines.push('');
    });
    const blob = new Blob([lines.join('\n')], { type: 'text/plain;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `核查清单-${state.project?.name || 'export'}.md`;
    a.click();
    toast('已导出');
  });
  $('btnExportDocx').addEventListener('click', () => exportReport('docx'));
  $('btnExportPdf').addEventListener('click', () => exportReport('pdf'));

  // 规范库
  $('btnImport').addEventListener('click', () => $('pdfFile').click());
  $('pdfFile').addEventListener('change', async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    $('btnImport').disabled = true;
    $('btnImport').textContent = '解析中…';
    try {
      const r = await api('/api/standards/import', { method: 'POST', body: fd });
      toast(`已入库 ${r.clauses} 条（${r.pages} 页）`);
      if (r.warnings?.length) r.warnings.forEach((w) => toast(w));
      await loadStandards();
      await loadOverview();
    } catch (err) {
      toast('导入失败：' + err.message);
    } finally {
      $('btnImport').disabled = false;
      $('btnImport').textContent = '上传 PDF 解析入库';
      e.target.value = '';
    }
  });

  $('btnRefreshGaps').addEventListener('click', loadGaps);
}

/* ------------------------------ 启动 ------------------------------ */
(async function init() {
  bindEvents();
  await Promise.all([loadOverview(), loadDomains(), loadProjects(), loadStandards()]);

  // 支持通过 URL 参数直达某个查询，便于分享与演示：
  //   http://127.0.0.1:8010/?q=疏散楼梯净宽&project=proj-xxxx
  const params = new URLSearchParams(location.search);
  const presetProject = params.get('project');
  if (presetProject) {
    const exists = state.projects.some((p) => p.id === presetProject);
    if (exists) {
      $('projectSelect').value = presetProject;
      await selectProject(presetProject);
    }
  }
  const presetQuery = params.get('q');
  if (presetQuery) {
    $('query').value = presetQuery;
    await doSearch();
  }
})();
/* ============ 原页核对 ============ */
// 把「第几页」变成看得见的原件。系统的主张是「每条结论都能指到
// 哪本规范、第几条、第几页」—— 在补上这一层之前，页码只是个数字，
// 用户仍要自己去翻 PDF；现在点一下就能看到原件并高亮该条。

const pvState = { hit: null, page: 0, total: 0, standardId: '' };

async function openPageView(hit) {
  if (!hit) return;
  const ov = $('pageviewOverlay');
  ov.classList.remove('hidden');

  pvState.hit = hit;
  pvState.page = hit.page || 1;
  pvState.standardId = hit.standard_id || '';

  $('pvStandard').textContent = sourceLabel(hit) || '—';
  $('pvClause').textContent = '第 ' + hit.clause_no + ' 条';
  await loadPageInfo();
  await renderPage();
}

async function loadPageInfo() {
  // 总页数用于禁用边界按钮；拿不到就按 1 页处理，按钮自然置灰
  pvState.total = 0;
  try {
    const info = await api('/api/clause/page-info?standard_id='
      + encodeURIComponent(pvState.standardId));
    pvState.total = info.pages || 0;
    if (!info.has_source) {
      $('pvBody').innerHTML = '<div class="empty-hint">'
        + '该规范未记录原件路径，无法显示原页（仅题录状态）</div>';
    }
  } catch (e) {
    // 拿不到页数不影响看图，忽略
  }
  updatePvNav();
}

function updatePvNav() {
  $('pvPage').textContent = '第 ' + pvState.page + ' 页'
    + (pvState.total ? ' / ' + pvState.total : '');
  $('pvPrev').disabled = pvState.page <= 1;
  $('pvNext').disabled = pvState.total > 0 && pvState.page >= pvState.total;
}

async function renderPage() {
  const body = $('pvBody');
  body.innerHTML = '<div class="empty-hint">加载中…</div>';

  const qs = new URLSearchParams({
    standard_id: pvState.standardId,
    clause_no: pvState.hit ? pvState.hit.clause_no : '',
    page: String(pvState.page),
  });

  try {
    const resp = await fetch('/api/clause/page-image?' + qs.toString());
    if (!resp.ok) {
      const msg = await resp.text();
      let detail = msg;
      try { detail = JSON.parse(msg).detail || msg; } catch (_) {}
      body.innerHTML = '<div class="empty-hint">' + esc(detail) + '</div>';
      return;
    }
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    body.innerHTML = '<img alt="规范原页第 ' + pvState.page + ' 页" src="' + url + '">';
    // 上一张图的 objectURL 要释放，否则翻页几十次会积累内存
    const img = body.querySelector('img');
    img.addEventListener('load', () => {
      if (pvState.lastUrl) URL.revokeObjectURL(pvState.lastUrl);
      pvState.lastUrl = url;
    });
    $('pvOpen').onclick = () => window.open(url, '_blank');
  } catch (e) {
    body.innerHTML = '<div class="empty-hint">原页加载失败：' + esc(e.message) + '</div>';
  }
  updatePvNav();
}

function closePageView() {
  $('pageviewOverlay').classList.add('hidden');
  // 释放最后一张图，避免内存常驻
  if (pvState.lastUrl) {
    URL.revokeObjectURL(pvState.lastUrl);
    pvState.lastUrl = null;
  }
}

$('pvClose').addEventListener('click', closePageView);
$('pageviewOverlay').addEventListener('click', (ev) => {
  if (ev.target === $('pageviewOverlay')) closePageView();
});
$('pvPrev').addEventListener('click', async () => {
  if (pvState.page > 1) { pvState.page -= 1; await renderPage(); }
});
$('pvNext').addEventListener('click', async () => {
  if (!pvState.total || pvState.page < pvState.total) {
    pvState.page += 1;
    await renderPage();
  }
});

