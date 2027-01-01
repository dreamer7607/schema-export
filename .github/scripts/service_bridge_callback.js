module.exports = async function serviceBridgeCallback({ github, context }) {
const p = context.payload.client_payload;
const action = context.payload.action;
const issueNumber = Number(p.source.issue_number);
if (!Number.isInteger(issueNumber) || issueNumber <= 0) throw new Error('Invalid source Issue number.');
const { owner, repo } = context.repo;
const issue = await github.rest.issues.get({ owner, repo, issue_number: issueNumber });
if (issue.data.user.login !== context.repo.owner || !issue.data.title.startsWith('[ROLLBACK PLAN]')) throw new Error('Source Issue identity mismatch.');

const BEGIN = '<!-- SERVICE_BRIDGE_STATE_BEGIN -->';
const END = '<!-- SERVICE_BRIDGE_STATE_END -->';
const body = issue.data.body || '';
const oldBlock = body.includes(BEGIN) && body.includes(END) ? body.split(BEGIN)[1].split(END)[0] : '';
const state = {};
for (const line of oldBlock.split(/\r?\n/)) {
  const i = line.indexOf('=');
  if (i > 0) state[line.slice(0, i).trim()] = line.slice(i + 1).trim();
}

const isPreview = p.mode === 'PREVIEW';
const batchNumbers = Array.isArray(p.plan.batch_numbers) ? p.plan.batch_numbers : [Number(p.plan.batch_number)];
if (!batchNumbers.length || batchNumbers.some(n => !Number.isInteger(Number(n)) || Number(n) < 1)) throw new Error('Invalid callback batch list.');
const batchSummaries = JSON.parse(process.env.VERIFY_BATCH_SUMMARIES || '{}');
const result = p.result || {};
const reserveRequired = isPreview && (issue.data.body || '').includes('UNDO_REDO_ACTION=');
const reserveFailed = reserveRequired && process.env.UNDO_REDO_RESERVE_OUTCOME !== 'success';
const reconcileOutcome = process.env.UNDO_REDO_RECONCILE_OUTCOME || '';
const recoveredAfterReadback = action === 'mdm.rollback.failed' && ['TARGET_APPLIED_AWAITING_PUSH', 'TARGET_ALREADY_PUSHED'].includes(reconcileOutcome);
const failed = (action === 'mdm.rollback.failed' && !recoveredAfterReadback) ||
  result.ok !== true && !recoveredAfterReadback ||
  process.env.VERIFY_OUTCOME !== 'success' && action !== 'mdm.rollback.failed' ||
  reserveFailed;
const summary = recoveredAfterReadback
  ? 'Apps Script response was ambiguous, but live Drive fingerprint exactly matches the approved target. Undo/Redo remains pending until the separate Git Push.'
  : process.env.VERIFY_SUMMARY || (result.ok === false ? result.error : JSON.stringify(result.data || result));

state.SERVICE_BRIDGE_REQUEST_ID = p.request_id;
state.SERVICE_BRIDGE_ARTIFACT_ID = String(p.artifact.id);
state.SERVICE_BRIDGE_ARTIFACT_DIGEST = p.artifact.digest;
state.SERVICE_BRIDGE_RUN_ID = String(p.source.run_id);
state.SERVICE_BRIDGE_TARGET_COMMIT = p.plan.target_commit;
state.SERVICE_BRIDGE_FOLDER_ID = p.plan.folder_id;
state.SERVICE_BRIDGE_EXPECTED_HEAD = process.env.VERIFY_EXPECTED_HEAD || state.SERVICE_BRIDGE_EXPECTED_HEAD || '';

const commentLines = [
  '## Service Bridge ' + (failed ? 'FAILED' : isPreview ? 'PREVIEW' : 'APPLY verified'),
  '',
  '- Request ID: ' + p.request_id,
  '- Target commit: ' + p.plan.target_commit,
  '- Batch count: ' + batchNumbers.length,
  '- Status: ' + (failed ? 'FAILED' : isPreview ? 'PREVIEW_READY' : 'APPLY_VERIFIED'),
  ''
];

for (const rawNumber of batchNumbers) {
  const batch = Number(rawNumber);
  const prefix = 'SERVICE_BRIDGE_BATCH_' + batch + '_';
  let status = failed ? (reconcileOutcome === 'PARTIAL_STATE_BLOCKED' ? 'PARTIAL_STATE_REQUIRES_MANUAL_RECONCILIATION' :
    reconcileOutcome === 'SOURCE_UNCHANGED_RETRY_ALLOWED' ? 'FAILED_NO_DRIVE_MUTATION' : 'FAILED') :
    isPreview ? 'PREVIEW_READY' : 'APPLY_VERIFIED';
  let hash = '';
  let detail = {};
  if (isPreview && !failed) {
    detail = batchSummaries[String(batch)] || {};
    hash = detail.plan_hash || '';
    if (!/^[0-9a-f]{64}$/i.test(hash)) { status = 'FAILED'; failed = true; }
  } else if (!isPreview) {
    hash = process.env.VERIFY_PLAN_HASH || state[prefix + 'PLAN_HASH'] || '';
    detail = result.data || {};
    if (!/^[0-9a-f]{64}$/i.test(hash)) { status = 'FAILED'; failed = true; }
  } else {
    hash = state[prefix + 'PLAN_HASH'] || '';
  }
  state[prefix + 'STATUS'] = status;
  if (hash) state[prefix + 'PLAN_HASH'] = hash;
  state.SERVICE_BRIDGE_BATCH_NUMBER = String(batch);
  commentLines.push('- Batch ' + batch + ': ' + status + (hash ? ' · plan hash ' + hash : ''));
  if (isPreview && status === 'PREVIEW_READY') {
    commentLines.push('  - CREATE: ' + (detail.create_count || 0) + ' · DELETE: ' + (detail.delete_count || 0));
    commentLines.push('  - CREATE paths: ' + JSON.stringify(detail.create_paths || []));
    commentLines.push('  - DELETE paths: ' + JSON.stringify(detail.delete_paths || []));
    commentLines.push('  - To approve this batch, add to the same Issue body:');
    commentLines.push('    SERVICE_BRIDGE_APPROVE_BATCH=' + batch);
    commentLines.push('    SERVICE_BRIDGE_APPROVED_PLAN_HASH=' + hash);
    commentLines.push('    SERVICE_BRIDGE_CONFIRM=APPLY ' + p.plan.folder_id + ' ' + hash.slice(0, 12));
  }
}

const batchStatuses = Object.keys(state).filter(k => /^SERVICE_BRIDGE_BATCH_\d+_STATUS$/.test(k)).map(k => state[k]);
const hasFailedBatch = batchStatuses.some(s => s === 'FAILED' || s.startsWith('FAILED_') || s.startsWith('PARTIAL_'));
state.SERVICE_BRIDGE_STATUS = hasFailedBatch ? 'FAILED' :
  (batchStatuses.includes('PREVIEW_READY') ? 'PREVIEW_READY' : 'APPLY_COMPLETE');
if (reconcileOutcome === 'TARGET_ALREADY_PUSHED') commentLines.push('', 'The MDM response was uncertain, but the target state and completed Push are already recorded in the Undo/Redo history. No further Push is required.');
else if (recoveredAfterReadback) commentLines.push('', 'The MDM response was uncertain, but the approved target state was verified from live Drive. The pending Undo/Redo transition is ready for the normal separate Push approval.');
else if (reconcileOutcome === 'SOURCE_UNCHANGED_RETRY_ALLOWED') commentLines.push('', 'Live Drive still matches the original source state. No file mutation was detected; the pending transition was safely cancelled. Start a fresh PREVIEW before retrying.');
else if (reconcileOutcome === 'PARTIAL_STATE_BLOCKED') commentLines.push('', 'Live Drive matches neither the source nor target fingerprint. The pending transition remains locked. Do not Push or retry; manual reconciliation is required.');
else if (reconcileOutcome === 'AMBIGUOUS_REQUIRES_MANUAL_RECONCILIATION') commentLines.push('', 'The MDM request start time was unavailable after a transport timeout. Pending remains locked because the Apps Script execution window could not be safely bounded. Do not retry; inspect live Drive and reconcile manually.');
else if (failed) commentLines.push('', 'No Git Push, Build or Deploy was started. Inspect the failed workflow before retrying.');
else if (!isPreview) commentLines.push('', 'Drive batch verification completed. Git Push and deployment remain separate approvals.');

const block = BEGIN + '\n' + Object.keys(state).sort().map(k => k + '=' + state[k]).join('\n') + '\n' + END;
let nextBody = body;
if (body.includes(BEGIN) && body.includes(END)) nextBody = body.replace(new RegExp(BEGIN + '[\\s\\S]*?' + END), block);
else nextBody = body.trimEnd() + '\n\n' + block;
if (!isPreview || failed) {
  nextBody = nextBody.split(/\r?\n/).filter(line => !/^SERVICE_BRIDGE_(APPROVE_BATCH|APPROVED_PLAN_HASH|CONFIRM)=/.test(line)).join('\n');
}
if (nextBody !== body) await github.rest.issues.update({ owner, repo, issue_number: issueNumber, body: nextBody });
await github.rest.issues.createComment({ owner, repo, issue_number: issueNumber, body: commentLines.join('\n') + '\n\n' + String(summary).slice(0, 6000) });
};
