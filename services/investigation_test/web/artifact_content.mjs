import {originalReply} from './execution_flow.mjs';

export function artifactContent(data, raw, label, ui) {
  const {node, facts, notice, card, button, rawDetails, download, loadSource} = ui;
  const c = node('div', null, 'content-panel'), meta = data.artifact ?? data.metadata ?? {};
  c.append(node('h4', label ?? '完整原件'), facts([['正文可用性', data.availability], ['原始主体', meta.case_id ? `case ${meta.case_id}` : meta.incident_id ? `incident ${meta.incident_id}` : meta.alert_id ? `alert ${meta.alert_id}` : null], ['原始 Run', meta.run_id], ['原件摘要', meta.sha256]]));
  if (data.availability !== 'available') c.append(notice('正文未标记 available；不能据 HTTP 200 认定原件完整可用。'));
  const content = data.content_json;
  const reply = originalReply(content);
  if (reply.raw != null) {
    if (reply.details.length) c.append(facts(reply.details));
    for (const part of reply.parts) {
      c.append(facts(part.details));
      if (part.text != null) c.append(node('pre', part.text));
    }
    if (!reply.parts.some(part => part.text != null)) c.append(notice('已保存模型响应，但没有可直接显示的正文；请展开完整原件查看。'));
  }
  if (content?.input_selection) c.append(facts([['冻结选入条数', content.input_selection.selected_count], ['冻结总成员数', content.input_selection.total_member_count], ['选入策略', content.input_selection.policy]]));
  for (const [incidentId, context] of Object.entries(content?.incidents ?? {})) {
    const scope = context.diagnosis_scope; if (!scope) continue;
    const source = card('C1 使用的事件诊断来源');
    source.append(facts([['原事件', incidentId], ['原 Run', scope.source_run_id], ['原输入工件', scope.input_artifact_id], ['原事件冻结选入/覆盖', `${scope.input_selection?.selected_count ?? '未记录'} / ${scope.analysis_coverage?.analyzed_count ?? '未记录'}`],
      ['本案选入/覆盖交集', `${scope.case_selected_alert_ids?.length ?? '未记录'} / ${scope.case_covered_alert_ids?.length ?? '未记录'}`], ['冻结输入摘要', scope.source_fingerprint]]));
    if (scope.source_run_id && scope.input_artifact_id) source.append(button('追溯原事件输入', () => loadSource(source, scope, incidentId)));
    c.append(source);
  }
  if (data.content_text != null) c.append(node('pre', data.content_text));
  if (content != null) c.append(rawDetails(content, '展开完整原件内容'));
  c.append(rawDetails(data, '查看完整 HTTP 包装与元数据'), download(raw, `${meta.id ?? 'response'}.json`)); return c;
}
