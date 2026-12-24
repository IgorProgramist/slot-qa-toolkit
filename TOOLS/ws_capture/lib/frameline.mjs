// One frames.jsonl line in the contract order (02_REQUIREMENTS/specs/frame_jsonl_contract.md).
export function frameLine({ seq, ts, dir, url, payload, binary = false, altered = false, note = null }) {
  if (!Number.isInteger(seq) || seq < 0) throw new Error(`frameLine: bad seq ${seq}`);
  if (dir !== 'in' && dir !== 'out') throw new Error(`frameLine: bad dir ${dir}`);
  if (altered && !note) throw new Error('frameLine: an altered frame needs a note');
  const isBinary = binary || Buffer.isBuffer(payload);
  const line = { seq, ts, dir, url, payload: Buffer.isBuffer(payload) ? payload.toString('base64') : payload };
  if (isBinary) line.binary = true;
  if (altered) line.altered = true;
  if (note !== null && note !== undefined) line.note = note;
  return JSON.stringify(line); // JSON.stringify never emits a raw line break, U+2028 stays inside the string
}
