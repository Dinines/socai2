"""Local-only node inspector; resolve saved records lazily without duplicating evidence."""

PANEL = """
<aside id="node-inspector" class="node-inspector" aria-labelledby="inspector-title">
<div class="inspector-heading"><span class="inspector-eyebrow">节点详情</span>
<h3 id="inspector-title">选择左侧节点</h3><p id="inspector-context" class="quiet"></p>
<p id="inspector-notice" role="status">点击流程中的阶段、模型或查询，查看实际保存的输入与输出。</p></div>
<div id="inspector-tabs" class="inspector-tabs" aria-label="详情内容" hidden>
<button type="button" data-view="overview" aria-pressed="true">概览与原因</button>
<button type="button" data-view="prompt" aria-pressed="false">提示词</button>
<button type="button" data-view="input" aria-pressed="false">输入</button>
<button type="button" data-view="output" aria-pressed="false">输出</button>
<button type="button" data-view="raw" aria-pressed="false">原始记录</button></div>
<div id="inspector-content" class="inspector-content" tabindex="0" aria-label="节点详情正文"></div>
</aside>
"""

STYLE = """
main.workbench-detail{max-width:1840px;padding-inline:clamp(12px,2vw,32px)}
.flow-workspace{display:grid;grid-template-columns:minmax(360px,5fr) minmax(460px,7fr);gap:24px;align-items:start}
.flow-navigation{min-width:0}.flow-navigation .flow-modules{margin-top:0}
.flow-navigation .flow-choice{display:block}.flow-navigation .flow-choice select{display:block;width:100%;margin-top:4px}
.flow-navigation .flow-lane{grid-template-columns:minmax(130px,36%) minmax(0,1fr);gap:12px;padding-block:7px}
.flow-navigation .flow-branches::before{left:-13px;width:12px}
.flow-navigation .flow-lanes{position:relative}.flow-navigation .flow-lanes::before{content:"";position:absolute;top:22px;bottom:22px;left:calc(18% - 2px);width:2px;background:var(--spine)}
.flow-navigation .flow-lane::after{display:none}
button.flow-node{font-family:inherit;text-align:left;cursor:pointer}
.flow-node:hover,.flow-node:focus-visible{outline:2px solid var(--ink);outline-offset:2px}
.flow-node[aria-current=true]{outline:2px solid #173f33;outline-offset:2px;box-shadow:0 0 0 4px #e8f1ed}
.node-inspector{position:sticky;top:16px;min-width:0;border:1px solid #c5d6cc;border-radius:10px;background:#fbfdfb;
display:flex;flex-direction:column;max-height:calc(100vh - 32px);min-height:430px;overflow:hidden}
.inspector-heading{flex-shrink:0;padding:16px 18px 12px;border-bottom:1px solid #d9e5dd;background:#f3f8f5;overflow:auto;max-height:32vh}
.inspector-eyebrow{font-size:11px;letter-spacing:.12em;color:#557565}.inspector-heading h3{font-size:18px;margin:3px 0 6px}
.inspector-heading p{font-size:12px;overflow-wrap:anywhere}.inspector-heading .inspector-failure{color:#8a302b;font-weight:600}
.inspector-tabs{display:flex;flex-shrink:0;flex-wrap:wrap;gap:4px;padding:10px 12px;border-bottom:1px solid #d9e5dd}
.inspector-tabs button,.inspector-related{border:1px solid #c5d6cc;background:white;border-radius:5px;color:#315c4e;padding:5px 9px;font:inherit;font-size:12px;cursor:pointer}
.inspector-tabs button[aria-pressed=true]{background:#234f42;color:white;border-color:#234f42}
.inspector-content{padding:14px 18px 20px;overflow:auto;min-height:0;overflow-wrap:anywhere;font-size:13px}
.inspector-content:empty{padding:0}.inspector-content h4{font-size:14px;margin:16px 0 7px}.inspector-content h4:first-child{margin-top:0}
.inspector-content pre{font-size:12px;max-height:none;margin:6px 0 16px;background:#eef4f0}
.inspector-content dl{grid-template-columns:7em minmax(0,1fr)}.inspector-content a{font-size:12px}
.inspector-related{display:block;width:100%;text-align:left;margin:6px 0}
.inspector-error{border-left:3px solid #c67970;padding:8px 10px;background:#fff0ec;margin:8px 0}
.inspector-error pre{background:transparent;margin-bottom:0;padding:0}
.inspector-empty{padding:14px;background:#f0f5f2;border-radius:6px;color:#536c60}
@media(max-width:980px){.flow-workspace{grid-template-columns:minmax(0,1fr);gap:18px}.node-inspector{position:static;max-height:80vh;min-height:320px}.inspector-heading{max-height:none}.flow-navigation .flow-choice select{width:auto}}
@media(max-width:520px){.flow-navigation .flow-lane{grid-template-columns:minmax(102px,35%) minmax(0,1fr)}.inspector-heading,.inspector-content{padding:12px}.inspector-tabs{padding:8px}.inspector-content dl{grid-template-columns:5.5em minmax(0,1fr)}}
"""

SCRIPT = r"""
const inspector = document.getElementById('node-inspector');
const inspectorTitle = document.getElementById('inspector-title');
const inspectorContext = document.getElementById('inspector-context');
const inspectorNotice = document.getElementById('inspector-notice');
const inspectorTabs = document.getElementById('inspector-tabs');
const inspectorContent = document.getElementById('inspector-content');
const recordElements = [...document.querySelectorAll('[data-record-kind]')];
const artifactElements = new Map(recordElements.filter(el => el.dataset.recordKind === 'artifact').map(el => [el.dataset.recordId, el]));
const stepElements = new Map(recordElements.filter(el => el.dataset.recordKind === 'step').map(el => [el.dataset.recordId, el]));
const parsedRecords = new WeakMap();
const inspectorData = JSON.parse(document.getElementById('inspector-data').textContent);
let selection = null;
function savedRecord(el) {
    if (!el) return null;
    if (!parsedRecords.has(el)) {
        const pre = el.querySelector(':scope > pre[data-record-json], :scope > details > pre[data-record-json]');
        parsedRecords.set(el, pre ? JSON.parse(pre.textContent) : null);
    }
    return parsedRecords.get(el);
}
function element(tag, text, className) {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    if (className) el.className = className;
    return el;
}
function display(value) { return typeof value === 'string' ? value : JSON.stringify(value, null, 2); }
function reasonDescription(value) {
    const code = typeof value === 'string' ? value : value?.code;
    return {
        source_member_mismatch: '引用来源的成员范围与声明范围不一致。',
        execution_receipt_is_not_evidence: '把查询或执行回执当作行为依据，未通过证据校验。',
        execution_receipt_not_conclusion_evidence: '把执行回执用于最终结论依据，未通过校验。',
        tool_budget_reserved_for_evidence: '为后续证据补查预留工具预算，本项已跳过。',
        source_not_connected: '该来源未接入，本项未执行。'
    }[code];
}
function block(title, value, parent = inspectorContent) {
    if (value === undefined || value === null) return false;
    const text = display(value), limit = inspectorData.config.preview_characters;
    parent.append(element('h4', title), element('pre', text.length > limit ? text.slice(0, limit) + '\n…（预览）' : text));
    if (text.length > limit) {
        const details = element('details');
        details.append(element('summary', '展开完整内容（' + text.length + ' 字符）'));
        details.addEventListener('toggle', () => {
            if (details.open && !details.querySelector('pre')) details.append(element('pre', text));
        });
        parent.append(details);
    }
    return true;
}
function empty(text) { inspectorContent.append(element('p', text, 'inspector-empty')); }
function sourceLink(el, label = '定位到完整原件 ↗') {
    if (!el) return;
    const a = element('a', label); a.href = '#' + el.id;
    inspectorContent.append(a);
}
function linkedArtifact(id) { return savedRecord(artifactElements.get(id)); }
function bodyOf(artifact) { return artifact?.content_json ?? artifact?.content_text; }
function knowledgeTextLink(artifactId, index, hit, alias, parent = inspectorContent) {
    if (hit.purpose === 'historical_case_reference' || typeof hit.record?.content !== 'string') return;
    const link = element('a', (alias ? '[' + alias + '] ' : '') + '打开冻结原文 · ' + (hit.record.title || '知识片段'));
    link.href = '#knowledge-' + artifactId + '-' + index;
    parent.append(link);
}
function knowledgeTextTarget(id) {
    const match = /^knowledge-([0-9a-f-]{36})-([0-9]+)$/.exec(id);
    if (!match) return null;
    const parent = artifactElements.get(match[1]), artifact = savedRecord(parent), body = bodyOf(artifact);
    const index = Number(match[2]), hit = body?.rows?.[index];
    if (artifact?.kind !== 'tool_response' || body?.tool_name !== 'knowledge' ||
        hit?.purpose === 'historical_case_reference' || typeof hit?.record?.content !== 'string') return null;
    const target = element('details');
    target.id = id;
    target.append(element('summary', hit.record.title || '知识原文'),
        element('p', '$.rows.' + index + '.record.content · ' + (hit.record_id || '未记录文档标识') +
            ' · ' + (hit.content_sha256 || '未记录版本指纹'), 'quiet'),
        element('pre', hit.record.content));
    parent.insertBefore(target, parent.querySelector(':scope > pre[data-record-json]'));
    return target;
}
function requestBody(artifact) {
    const body = bodyOf(artifact) || {};
    return body.body || body.request || body.payload?.body || body.payload || body;
}
function responsePayload(artifact) {
    const body = bodyOf(artifact) || {};
    return body.payload || body;
}
function knowledgeReceipts(runId) {
    const values = [];
    for (const [id, el] of artifactElements) {
        if (el.dataset.runId !== runId) continue;
        const artifact = linkedArtifact(id), body = bodyOf(artifact);
        if (artifact?.kind !== 'tool_response' || body?.tool_name !== 'knowledge') continue;
        let metadata = body.source_metadata || {};
        for (const [sid, summaryEl] of artifactElements) {
            if (summaryEl.dataset.runId !== runId) continue;
            const summary = bodyOf(linkedArtifact(sid));
            const source = Array.isArray(summary?.sources) && summary.sources.find(s => s.artifact_id === id);
            if (source?.source_metadata) { metadata = source.source_metadata; break; }
        }
        values.push({artifact, body, metadata});
    }
    return values;
}
let knowledgeMaterials;
function knowledgeOriginalFields(runId, keys) {
    const fields = new Map();
    for (const key of keys) for (const p of key.source_paths || []) {
        fields.set(JSON.stringify([p.alert_id, p.material_id, p.source_path]), p);
    }
    if (!fields.size) return;
    const contexts = [...artifactElements.values()].filter(el => el.dataset.runId === runId &&
        el.dataset.schemaVersion === 'socai2.baseline-context.v1' && savedRecord(el)?.kind === 'source_snapshot');
    const frozen = contexts.length === 1 ? savedRecord(contexts[0]) : null;
    const context = bodyOf(frozen);
    const list = element('details');
    list.append(element('summary', '核对本轮查询关联的原字段（' + fields.size + '）'));
    inspectorContent.append(list);
    list.addEventListener('toggle', () => {
        if (!list.open || list.children.length > 1) return;
        const raw = document.querySelector('#knowledge-material-records pre');
        knowledgeMaterials ??= new Map((raw ? JSON.parse(raw.textContent) : []).map(r => [r.id, r]));
        for (const p of fields.values()) {
            const origin = element('details');
            origin.dataset.knowledgeField = p.source_path;
            origin.dataset.member = p.alert_id;
            origin.append(element('summary', p.alert_id + ' · ' + p.source_path));
            list.append(origin);
            const member = context?.alerts?.[p.alert_id], material = knowledgeMaterials.get(p.material_id);
            const matches = member?.material?.id === p.material_id && material?.alert_id === p.alert_id &&
                material?.tenant_id === frozen?.tenant_id;
            const parts = p.source_path.split('.').slice(1);
            let original;
            if (parts[0] === 'alert') { original = member?.alert; parts.shift(); }
            else if (matches) { original = material; if (parts[0] === 'material') parts.shift(); }
            for (const part of parts) original = original && Object.hasOwn(original, part) ? original[part] : undefined;
            origin.append(original === undefined ? element('p', '此快照缺少对应的冻结字段。', 'quiet') :
                element('pre', display(original)));
        }
    });
}
function showKnowledge(view, row, artifacts) {
    const entry = knowledgeReceipts(row.run_id).find(r => r.artifact.step_id === row.id || r.artifact.id === row.id);
    if (!entry || view === 'raw' || view === 'prompt') return false;
    const {body, metadata} = entry;
    const keys = body.actual_args?.parameters?.selectors || [];
    const purposeKeys = keys.filter(k => k.purpose);
    inspectorContent.append(element('p', '知识用于技术解释、取证指导和历史案例参考；相关度不代表本案事实置信度。', 'quiet'));
    block('未查询的目标', metadata.not_queried_purposes);
    const plan = body.actual_args?.parameters?.knowledge_query_plan;
    if (plan?.deferred_queries?.length) {
        block('知识查询预算', {候选: plan.candidate_count, 入选: keys.length, 上限: plan.max_queries,
            实际开始检索: (metadata.queries || []).length});
        block('因查询预算未查的范围', plan.deferred_queries.map(q => ({
            用途: q.purpose, 成员: q.alert_ids, 问题范围: q.question_scopes, 原材料字段: q.source_paths
        })));
    }
    const fullText = metadata.retrieval_method === 'postgresql_english_full_text' ||
        (body.rows || []).some(hit => hit.match_basis === 'english_full_text_current_runbook');
    if (view === 'input') knowledgeOriginalFields(row.run_id, [...(fullText ? keys : purposeKeys), ...(plan?.deferred_queries || [])]);
    if (fullText) {
        inspectorContent.append(element('h4', 'PostgreSQL 英文全文检索'));
        if (view === 'input') block('检索标题与原字段', keys.map(k => ({标题: k.value, 原字段: k.source_paths})));
        if (view === 'overview') block('检索回执', {状态: body.state, 命中行数: body.returned_rows,
            截断: body.truncated, 规则版本: metadata.rules_sha256, 错误: body.error});
        if (view === 'output') {
            if (!body.rows?.length) empty(body.state === 'completed' && body.returned_rows === 0 ?
                '本次全文检索没有返回文档。' : '没有保存命中行。');
            for (const [index, hit] of (body.rows || []).entries()) {
                const missing = ['record_id', 'content_sha256', 'purpose'].filter(field => !hit[field]);
                const reason = hit.input_exclusion || (missing.length ? 'knowledge_metadata_incomplete' : null);
                block(hit.record?.title || '命中文档', {处置: reason ? '留在检索回执' : '可供 C3 选择',
                    原因: reason || undefined, 说明: ({
                        knowledge_fulltext_guidance_not_declared: '文档未声明可用于取证指导。',
                        knowledge_metadata_incomplete: '冻结回执缺少核验所需字段。',
                        knowledge_question_not_in_scope: '文档声明的问题与本次命中成员的原题不符。',
                        applicability_conflict: '文档的适用条件与冻结材料冲突。',
                        required_condition_unknown: '冻结材料不足以核实文档的适用条件。',
                        comparable_topic_missing: '冻结材料中没有可对照的适用主题。'
                    })[reason], 缺项: reason === 'knowledge_metadata_incomplete' ? missing : undefined,
                    声明用途: hit.purpose_label, 匹配成员: hit.query_alert_ids, 适用条件: hit.applicability});
                knowledgeTextLink(entry.artifact.id, index, hit);
            }
        }
        return true;
    }
    if (!purposeKeys.length) {
        empty('本记录未保存按目标的检索详情。原有参数和结果可在“原始记录”查看。');
        block('实际状态', {state: body.state, error: body.error});
        return true;
    }
    if (view === 'overview') {
        block('本地嵌入与检索', {model: metadata.model, dimension: metadata.dimension,
            method: metadata.retrieval_method, collection: metadata.collection, profile_sha256: metadata.profile_sha256});
        block('实际调用记录', metadata.calls);
        block('错误或未查询原因', metadata.error || metadata.unavailable_reason || body.error);
    }
    for (const key of purposeKeys) {
        const receipt = (metadata.queries || []).find(q => q.object_key === key.object_key);
        inspectorContent.append(element('h4', key.purpose_label || key.purpose));
        if (view === 'overview') {
            block('执行情况', receipt || {state: body.state === 'skipped' ? '未查询' : '未记录目标回执', error: body.error});
            block('用途', key.use);
        } else if (view === 'input') {
            block('实际检索文本', key.value);
            block('材料来源', key.source_paths);
            block('筛选与限制', {filters: key.filters, facets: key.facets, candidate_limit: key.candidate_limit,
                limit: key.limit, score_threshold: key.score_threshold, query_alert_ids: key.alert_ids});
        } else if (view === 'output') {
            const hits = (body.rows || []).filter(r => r.object_key === key.object_key);
            block('候选筛选（相似不等于适用）', receipt?.candidates?.map(c => c.reason === 'knowledge_index_content_hash_mismatch'
                ? {...c, 说明: '索引指纹与本次读取的原件不一致，已排除该篇。'} : c));
            if (receipt?.outcome === 'filtered') empty('检索有候选，但均因适用条件或来源版本被排除；未继续补搜。');
            else if (!hits.length) empty(receipt?.state === 'completed' && receipt.returned_rows === 0 ?
                '该目标查询完成，无符合条件的片段。' : '没有保存命中片段，请结合实际状态查看。');
            for (const hit of hits) {
                if (hit.purpose === 'historical_case_reference') {
                    block('历史来源与版本', hit.record?.history);
                    block('历史分诊（已有判断）', hit.record?.triage);
                    block('历史人工反馈（人工陈述）', hit.record?.feedback);
                }
                block(hit.record?.title || '知识片段', {purpose: hit.purpose_label, use: hit.use,
                    similarity: hit.similarity, document: hit.purpose === 'historical_case_reference' ?
                        {id: hit.record?.id, title: hit.record?.title, source_url: hit.record?.source_url} : hit.record,
                    content_sha256: hit.content_sha256,
                    applicability: hit.applicability,
                    limitations: hit.limitations});
                knowledgeTextLink(entry.artifact.id, body.rows.indexOf(hit), hit);
            }
            block('返回范围', receipt);
        }
    }
    sourceLink(artifactElements.get(entry.artifact.id));
    return true;
}
function* knowledgeInputs(request, receipts) {
    const content = bodyOf(request), payload = content?.payload || content;
    for (const [alias, source] of Object.entries(payload?.source_map || {})) {
        const receipt = receipts.find(r => r.artifact.id === source?.ref?.id &&
            ['tenant_id', 'case_id', 'run_id'].every(key => r.artifact[key] === request[key]));
        const match = /^\$\.rows\.(\d+)(?:\.record\.(triage|feedback))?$/.exec(source?.ref?.source_path || '');
        const index = match ? Number(match[1]) : -1, hit = receipt?.body.rows?.[index];
        if (hit) yield {alias, source, receipt, index, hit, part: match[2]};
    }
}
document.addEventListener('toggle', event => {
    const card = event.target;
    if (!card.open || !card.matches('details[data-guide-question]') || card.dataset.guidesRead) return;
    card.dataset.guidesRead = 'true';
    const runId = card.dataset.runId, question = card.dataset.guideQuestion;
    const links = element('ul'), seen = new Set();
    let receipts;
    for (const el of stepElements.values()) {
        if (el.dataset.runId !== runId) continue;
        const step = savedRecord(el);
        if (step?.kind !== 'model' || step.stage_code !== 'C4.deep' || step.question_id !== question) continue;
        const request = linkedArtifact(step.input_artifact_id);
        if (request?.kind !== 'model_request' || request.step_id !== step.id || request.run_id !== runId) continue;
        receipts ??= knowledgeReceipts(runId);
        for (const {receipt, index, hit} of knowledgeInputs(request, receipts)) {
            const key = receipt.artifact.id + '-' + index;
            if (hit.purpose !== 'investigation_guidance' || seen.has(key) || typeof hit.record?.content !== 'string') continue;
            const item = element('li');
            knowledgeTextLink(receipt.artifact.id, index, hit, null, item);
            seen.add(key); links.append(item);
        }
    }
    if (seen.size) card.querySelector(':scope > p')?.after(element('h4', '本题深查请求中的指引'), links);
}, true);
function showKnowledgeUsage(row, requests) {
    if (!requests.length) return;
    const receipts = knowledgeReceipts(row.run_id);
    if (!receipts.length) return;
    let found = false;
    const emptyState = {parsed: '原答已解析，未见结构化引用', missing: '未保存原答', unreadable: '原答无法解析',
        unverified: '原答归属或校验未能核实', partial: '已核实片段中未见该引用，其余正文无法解析'};
    const admission = {retained: '已签收并解析到该来源', not_retained: '签收中未保留该字段的来源', unverified: '签收无法核实'};
    for (const request of requests) {
        const saved = bodyOf(request), payload = saved?.payload || saved;
        block('本次知识未送入／合并原因', (payload?.omissions || []).filter(o =>
            o.knowledge_identity || o.reason === 'duplicate_knowledge_version' ||
            receipts.some(r => r.artifact.id === o.ref?.id && o.ref.source_path?.startsWith('$.rows.'))));
        const answer = inspectorData.knowledge_outputs?.[request.id];
        const used = [], originals = [];
        for (const {alias, source, receipt, index, hit, part} of knowledgeInputs(request, receipts)) {
            const fields = answer?.citations?.[alias] || [];
            originals.push([receipt.artifact.id, index, hit, alias]);
            used.push({request_id: request.id, source_id: alias, purpose: hit.purpose_label || hit.purpose || '未记录目标',
                title: hit.record?.title, document_id: hit.record_id, content_sha256: hit.content_sha256,
                historical_source: hit.record?.history?.source, source_role: source.ref?.role,
                merged_query_origins: source.knowledge?.origins,
                referenced_part: part || '完整知识片段',
                retrieved: '已检索到', input: '已进入本次输入', output: fields.length ?
                    (answer.state === 'partial' ? '已核实片段中有结构化引用，其余正文无法解析' : '原答有结构化引用') :
                    (emptyState[answer?.state] || '缺少本次原答核对记录'),
                original_content_path: answer?.content_path,
                citation_fields: fields.map(f => ({path: f.path, 签收: admission[f.admission]})),
                artifact_id: receipt.artifact.id, source_path: source.ref.source_path});
        }
        if (!used.length) continue;
        found = true;
        block('本次模型的知识使用关联', used);
        sourceLink(artifactElements.get(answer?.original_id), '打开本次模型原答');
        sourceLink(artifactElements.get(answer?.receipt_id), '打开本次签收回执');
        for (const source of originals) knowledgeTextLink(...source);
    }
    if (!found) empty('本轮有知识查询记录，但本次模型输入未找到可定位的知识片段引用。');
    else inspectorContent.append(element('p', '这里核对 source_ids、evidence_ids、support_ids、counter_ids 四类字段。引用质量问题可在概览的引用检查中查看。', 'quiet'));
}
function relatedArtifacts(row, el) {
    if (el.dataset.recordKind === 'artifact') return [row];
    const runId = el.dataset.runId;
    const stepIds = new Set(el.dataset.recordKind === 'step' ? [row.id] : []);
    let priorSize;
    do {
        priorSize = stepIds.size;
        for (const child of stepElements.values()) {
            if (child.dataset.runId === runId && stepIds.has(child.dataset.parentStepId)) stepIds.add(child.dataset.recordId);
        }
    } while (stepIds.size !== priorSize);
    const ids = new Set([row.input_artifact_id, row.output_artifact_id, row.reused_artifact_id].filter(Boolean));
    for (const [id, item] of artifactElements) {
        if (item.dataset.runId !== runId) continue;
        if (el.dataset.recordKind === 'step' && stepIds.has(item.dataset.stepId)) ids.add(id);
        if (el.dataset.recordKind === 'run' && item.dataset.runId === row.id && !item.dataset.stepId) ids.add(id);
    }
    return [...ids].map(linkedArtifact).filter(a => a && a.run_id === runId);
}
function modelErrors(row, artifacts, kind) {
    const errors = [];
    if (kind === 'step' && row.error != null) errors.push(['步骤错误 / 跳过原因', row.error]);
    if (kind === 'run' && row.stop_reason != null && !['stage_output_saved', 'final_delivery_saved'].includes(row.stop_reason))
        errors.push(['本轮停止原因', row.stop_reason]);
    for (const artifact of artifacts) {
        if (artifact.kind !== 'model_response') continue;
        const payload = responsePayload(artifact);
        for (const key of ['validation_error', 'error', 'provider_error', 'transport_error']) {
            if (payload[key] != null) errors.push([key + ' · ' + artifact.id, payload[key]]);
        }
    }
    return errors;
}
function resetInspector() {
    selection = null;
    for (const node of flow.querySelectorAll('[aria-current]')) node.removeAttribute('aria-current');
    inspectorTitle.textContent = '选择左侧节点';
    inspectorContext.textContent = '';
    inspectorNotice.className = '';
    inspectorNotice.textContent = '点击流程中的阶段、模型或查询，查看实际保存的输入与输出。';
    inspectorTabs.hidden = true;
    inspectorContent.replaceChildren();
}
function selectNode(node, target) {
    resetInspector();
    const label = node.textContent.trim();
    const panel = flow.querySelector('.flow-panel:not([hidden])');
    inspectorContext.textContent = flow.querySelector('[data-choice]:not([hidden]) select')?.selectedOptions[0]?.textContent || '';
    inspectorTitle.textContent = label;
    node.setAttribute('aria-current', 'true');
    let el = target ? document.getElementById(target) : null;
    let row = savedRecord(el);
    if (el?.dataset.recordKind === 'artifact' && ['model_request', 'model_response'].includes(row?.kind)) {
        const step = stepElements.get(row.step_id);
        if (step) { el = step; row = savedRecord(el); }
    }
    // Only the currently selected Run can populate this panel.
    if (el && panel?.dataset.runId && (el.dataset.runId || row?.id) !== panel.dataset.runId) {
        inspectorNotice.textContent = '记录不属于当前轮次，请重新选择。'; return;
    }
    if (!row) {
        const states = {
            no_route: '本轮没有分派这条路线，因此没有对应的输入或输出。',
            skipped: '本轮已跳过此节点，未保存可查阅的执行记录。',
            not_applicable: '本轮记录为不适用，没有单独的执行记录。',
            missing: '当前快照未记录此节点。不能据此判断已执行或已成功。'
        };
        inspectorNotice.textContent = states[node.dataset.state] || '此节点没有关联的保存记录。';
        empty('请选择有记录的阶段、模型或查询查看原件。'); return;
    }
    const artifacts = relatedArtifacts(row, el);
    const errors = modelErrors(row, artifacts, el.dataset.recordKind);
    if (node.title && !errors.length && !['stage_output_saved', 'final_delivery_saved'].includes(node.title))
        errors.push(['节点记录的原因', node.title]);
    selection = {el, row, artifacts, errors};
    inspectorTabs.hidden = false;
    inspectorNotice.textContent = errors.length ? '存在错误或限制，详见“概览与原因”。输入与输出以实际保存记录为准。' :
        '以下内容来自本轮已保存记录；执行状态与模型结论是否可采用分别查看。';
    inspectorNotice.className = errors.length ? 'inspector-failure' : '';
    showInspectorView('overview');
}
function showDelivery(el, row) {
    const delivery = inspectorData.runs[el.dataset.runId];
    const receipt = bodyOf(row);
    const isResultReceipt = el.dataset.recordKind === 'artifact' &&
        (receipt?.type === 'delivery_receipt' || delivery?.results.some(r => r.id === receipt?.outcome?.result_id));
    if (el.dataset.recordKind !== 'run' && !isResultReceipt &&
        !(row.kind === 'stage' && ['A', 'I', 'C6'].includes(row.stage_code))) return false;
    inspectorContent.append(element('h4', '本轮业务结论'));
    if (!delivery?.results.length) {
        empty('当前快照未保存同一主体、同一 Run 的业务结果；不能据原答或其他轮次补成结论。');
        return true;
    }
    const labels = {rationale:'原判定理由', summary:'诊断摘要', conclusion:'原结论'};
    const run = savedRecord(recordElements.find(r => r.dataset.recordKind === 'run' && r.dataset.runId === el.dataset.runId));
    for (const result of delivery.results) {
        inspectorContent.append(element('p', result.table + ' · ' + result.id, 'quiet'));
        if (!result.has_conclusion) empty('已保存结果记录，未保存业务判定或结论正文；保留实际记录状态。');
        for (const [key, label] of Object.entries(labels)) block(label, result.fields[key]);
        const outcome = result.saved_adoption?.outcome;
        const adopted = outcome?.adopted === true ? 'adopted' : outcome?.adopted === false ? 'not_adopted' : outcome?.adoption?.state;
        const adoptionNames = {adopted:'已采用', not_adopted:'未采用', unverified:'无法确认'};
        const facts = element('dl');
        for (const [label, value] of [
            ['业务判定', result.fields.verdict ?? result.fields.conclusion_state ?? (result.has_conclusion ? '见原结论' : '未保存')],
            ['执行状态', run?.state], ['交付状态', result.fields.delivery_state ?? run?.delivery_state],
            ['结果记录状态', result.fields.state],
            ['结构与保存校验', result.fields.validation_state ?? '未保存独立字段'],
            ['引用质量', '见独立引用检查；不由执行或采用状态推断'],
            ['待核事项', result.fields.delivery_assessment?.review_items?.state ?? '见保存原文'],
            ['保存时采用', adoptionNames[adopted] ?? adopted ?? '无法确认'],
            ['当前采用', adoptionNames[result.current_adoption.state] ?? result.current_adoption.state],
            ['置信度', result.fields.confidence], ['结论来源', result.fields.conclusion_origin]]) {
            if (value != null) facts.append(element('dt', label), element('dd', String(value)));
        }
        inspectorContent.append(element('h4', '分项状态'), facts);
        block('保存时采用回执', result.saved_adoption?.outcome ?? '未保存采用回执，无法确认');
        block('快照中的当前采用', result.current_adoption);
        sourceLink(artifactElements.get(result.saved_adoption?.artifact_id));
        block('材料缺口与待核事项（保存原文）', Object.keys(result.review).length ? result.review : '未保存独立待核事项字段，不能据此判断无缺口');
        block('交付与待核记录', result.fields.delivery_assessment);
    }
    inspectorContent.append(element('p', '业务判定、交付完整性、引用质量与采用分别记录；本页不据保存或采用状态判定模型质量通过。', 'quiet'));
    return true;
}
function showCitations(responses) {
    inspectorContent.append(element('h4', '引用质量（独立记录）'));
    let found = false;
    for (const response of responses) {
        const review = responsePayload(response)?.citation_review;
        if (!review) continue;
        block('引用检查 · ' + response.id, review); sourceLink(artifactElements.get(response.id)); found = true;
    }
    if (!found) empty('未保存独立引用检查记录，无法据此判断引用通过；历史校验错误仍保留。');
}
function attemptName(artifact, artifacts) {
    const step = savedRecord(stepElements.get(artifact.step_id));
    if (step?.stage_code !== 'C3') return '模型';
    const request = artifacts.find(a => a.kind === 'model_request' && a.step_id === artifact.step_id);
    const body = bodyOf(request);
    return body?.payload?.section_completion || body?.section_completion ? 'C3 补答' : 'C3 初答';
}
function showInspectorView(view) {
    if (!selection) return;
    for (const button of inspectorTabs.querySelectorAll('button')) button.setAttribute('aria-pressed', String(button.dataset.view === view));
    inspectorContent.replaceChildren(); inspectorContent.scrollTop = 0;
    const {el, row, artifacts, errors} = selection;
    const requests = artifacts.filter(a => a.kind === 'model_request');
    const responses = artifacts.filter(a => a.kind === 'model_response');
    const deliveryShown = ['overview', 'output'].includes(view) && showDelivery(el, row);
    if (showKnowledge(view, row, artifacts)) return;
    if (['overview', 'input', 'output'].includes(view)) showKnowledgeUsage(row, requests);
    if (view === 'overview') {
        const facts = element('dl');
        const labels = {id:'记录 ID', stage_code:'流程编号', kind:'类型', state:'执行状态', delivery_state:'交付状态',
            validation_state:'校验状态', returned_rows:'返回行数', started_at:'开始（北京）', ended_at:'结束（北京）', model:'模型', provider:'提供方'};
        for (const [key, label] of Object.entries(labels)) {
            if (row[key] == null) continue;
            let value = display(row[key]);
            if (['started_at', 'ended_at'].includes(key) && !Number.isNaN(Date.parse(row[key]))) {
                value = new Date(row[key]).toLocaleString('zh-CN', {timeZone:'Asia/Shanghai', hour12:false});
            }
            facts.append(element('dt', label), element('dd', value));
        }
        inspectorContent.append(facts);
        if (el.dataset.recordKind === 'run') block('结束记录', row.stop_reason);
        const citationRecords = el.dataset.recordKind === 'run' || deliveryShown ? [...artifactElements.values()]
            .filter(a => a.dataset.runId === el.dataset.runId).map(savedRecord) : artifacts;
        if (deliveryShown || responses.length) showCitations(citationRecords);
        for (const [label, value] of errors) {
            const box = element('div', undefined, 'inspector-error'); block(label, value, box);
            const explanation = reasonDescription(value);
            if (explanation) box.append(element('p', explanation));
            inspectorContent.append(box);
        }
        if (!errors.length) inspectorContent.append(element('p', '该记录未保存错误原因；这不代表模型正文质量已经通过。', 'quiet'));
        for (const response of responses) {
            const payload = responsePayload(response);
            block('模型校验明细', payload.validation_diagnostics);
            block('用量', bodyOf(response)?.usage);
        }
        if (row.returned_rows === 0) inspectorContent.append(element('p', '查询完成，返回 0 行；不代表相关行为不存在或已确认安全。', 'quiet'));
        const children = recordElements.filter(child => child.dataset.recordKind === 'step' &&
            (el.dataset.recordKind === 'run' ? child.dataset.runId === row.id : child.dataset.parentStepId === row.id));
        if (children.length) inspectorContent.append(element('h4', '关联步骤'));
        for (const child of children) {
            const button = element('button', child.querySelector('summary').textContent, 'inspector-related');
            button.type = 'button'; button.dataset.inspectTarget = child.id; inspectorContent.append(button);
        }
        sourceLink(el);
    } else if (view === 'prompt') {
        let count = 0;
        for (const request of requests) {
            const body = requestBody(request);
            inspectorContent.append(element('h4', attemptName(request, artifacts) + '请求 · ' + request.id));
            if (block('系统指令', body.instructions)) count++;
            for (const [i, message] of (Array.isArray(body.messages) ? body.messages : []).entries()) {
                if (['system', 'developer'].includes(message.role)) {
                    block(message.role + ' · 消息 ' + (i + 1), message.content); count++;
                }
            }
            sourceLink(artifactElements.get(request.id));
        }
        if (!count) empty('此节点未保存独立的 system / developer 提示词。阶段节点可通过“概览与原因”进入关联模型调用。');
    } else if (view === 'input') {
        let count = 0;
        if (block('实际调用参数', row.actual_args)) count++;
        for (const request of requests) {
            const body = requestBody(request);
            inspectorContent.append(element('h4', attemptName(request, artifacts) + '输入 · ' + request.id));
            for (const [i, message] of (Array.isArray(body.messages) ? body.messages : []).entries()) {
                if (!['system', 'developer'].includes(message.role)) {
                    block((message.role || '未标角色') + ' · 消息 ' + (i + 1), message.content ?? message);
                    if (message.tool_calls) block('工具调用', message.tool_calls);
                    count++;
                }
            }
            if (block('输入', body.input)) count++;
            const config = Object.fromEntries(Object.entries(body).filter(([key]) => !['messages', 'input', 'instructions'].includes(key)));
            block('模型参数与输出约束', config);
            sourceLink(artifactElements.get(request.id));
        }
        const input = linkedArtifact(row.input_artifact_id);
        if (input && input.run_id === el.dataset.runId && input.kind !== 'model_request') { block('保存的输入', bodyOf(input)); count++; }
        if (!input && el.dataset.recordKind === 'step') {
            const runEl = recordElements.find(r => r.dataset.recordKind === 'run' && r.dataset.runId === el.dataset.runId);
            const frozen = linkedArtifact(savedRecord(runEl)?.input_artifact_id);
            if (frozen && frozen.run_id === el.dataset.runId) {
                block('本轮冻结上下文（不代表全部送入本次模型）', bodyOf(frozen));
                sourceLink(artifactElements.get(frozen.id)); count++;
            }
        }
        if (el.dataset.recordKind === 'artifact' && row.kind === 'input_snapshot') {
            block('本轮冻结输入', bodyOf(row)); count++;
        }
        for (const artifact of artifacts.filter(a => a.kind === 'tool_request')) { block('查询请求', bodyOf(artifact)); count++; }
        if (!count) empty('此节点未绑定独立输入工件。输入是否完整需结合关联步骤和本轮冻结材料核对。');
    } else if (view === 'output') {
        let count = 0;
        const originals = artifacts.filter(a => bodyOf(a)?.type === 'model_original_response');
        for (const original of originals) {
            block(attemptName(original, artifacts) + '原始答复 · ' + original.id, bodyOf(original));
            sourceLink(artifactElements.get(original.id)); count++;
        }
        for (const response of responses) {
            const payload = responsePayload(response);
            const raw = Object.hasOwn(payload, 'raw') ? payload.raw : payload;
            const original = originals.find(a => a.step_id === response.step_id);
            inspectorContent.append(element('h4', attemptName(response, artifacts) +
                (original ? '程序接收结果 · ' : '保存答复（未关联独立原答） · ') + response.id));
            if (raw == null) empty('未保存模型原答，请查看错误回执。');
            else {
                const choices = Array.isArray(raw.choices) ? raw.choices : [];
                if (choices.length) for (const [i, choice] of choices.entries()) {
                    block('保存正文 · 回答 ' + (i + 1), choice.message?.content ?? choice.text);
                    block('结束原因', choice.finish_reason);
                    block('拒绝信息', choice.message?.refusal);
                }
                else block('原始输出', raw);
            }
            block('校验错误', payload.validation_error);
            sourceLink(artifactElements.get(response.id)); count++;
        }
        const output = linkedArtifact(row.output_artifact_id);
        const outputs = new Map();
        if (output && output.run_id === el.dataset.runId && output.kind !== 'model_response') outputs.set(output.id, output);
        if (el.dataset.recordKind === 'artifact' && !['input_snapshot', 'tool_request', 'model_request', 'model_response'].includes(row.kind)) outputs.set(row.id, row);
        for (const artifact of artifacts.filter(a => a.kind === 'tool_response')) outputs.set(artifact.id, artifact);
        for (const artifact of artifacts.filter(a => bodyOf(a)?.type === 'c3_section_completion')) outputs.set(artifact.id, artifact);
        for (const artifact of outputs.values()) {
            const body = bodyOf(artifact);
            if (body?.type === 'c3_section_completion' && body.state === 'merged') {
                block('程序合并结果（非模型原答）', body.merged_sections);
                block('合并字段的原答来源', body.field_origins);
            } else block(body?.type === 'c3_section_completion' ? '补答计划与保留部分（' + body.state + '）' :
                '保存的输出 · ' + artifact.kind, body);
            sourceLink(artifactElements.get(artifact.id)); count++;
        }
        if (!count && !deliveryShown) empty('此节点未保存独立输出。失败、跳过或未执行都不能当作返回空结果。');
    } else if (view === 'raw') {
        block('完整记录', row); sourceLink(el);
        for (const artifact of artifacts) {
            if (artifact.id === row.id) continue;
            const details = element('details'); details.append(element('summary', artifact.kind + ' · ' + artifact.id));
            details.addEventListener('toggle', () => {
                if (details.open && !details.querySelector('pre')) details.append(element('pre', display(artifact)));
            });
            inspectorContent.append(details);
        }
    }
}
inspectorTabs.addEventListener('click', event => {
    const button = event.target.closest('[data-view]');
    if (button) showInspectorView(button.dataset.view);
});
inspectorContent.addEventListener('click', event => {
    const button = event.target.closest('[data-inspect-target]');
    if (button) selectNode(button, button.dataset.inspectTarget);
});
flow.addEventListener('click', event => {
    const node = event.target.closest('.flow-node');
    if (!node) return;
    event.preventDefault();
    selectNode(node, node.getAttribute('href')?.slice(1));
    if (window.matchMedia('(max-width:980px)').matches) inspector.scrollIntoView({block:'start'});
});
"""
