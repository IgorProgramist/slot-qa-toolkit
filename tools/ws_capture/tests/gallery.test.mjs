// The gallery mode of the walk, without a browser: which pictures are kept, what is refused, when the walk must stop.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { gallery, main, walkGuard, WalkStop } from '../screens.mjs';

const shot = (state, content = state) => ({ state, png: Buffer.from(content) });

test('identical pictures are kept once', () => {
  const found = gallery([shot('main', 'a'), shot('menu', 'b'), shot('paytable', 'a')]);
  assert.deepEqual(found.map((s) => s.state), ['main', 'menu']);
});

test('at most 10, one of every state before a second screen of any', () => {
  const many = [...Array.from({ length: 12 }, (_, i) => shot('paytable', `p${i}`)), shot('store', 's'), shot('store_details', 'd')];
  const found = gallery(many);
  assert.equal(found.length, 10);
  assert.deepEqual(found.map((s) => s.state).filter((state) => state !== 'paytable'), ['store', 'store_details']);
});

test('fewer than 10 different pictures stay fewer', () => {
  assert.equal(gallery([shot('main'), shot('menu')]).length, 2);
});

test('the guard is quiet on a clean run with its one demo spin', () => {
  assert.doesNotThrow(walkGuard({ stopped: () => null, spins: () => 1 }));
});

test('a second spin request stops the walk, and the queue with it', () => {
  const guard = walkGuard({ stopped: () => null, spins: () => 2 });
  assert.throws(guard, (error) => error instanceof WalkStop && /DO NOT COMMIT/.test(error.message));
});

test('a 429 or 403 stops the walk with exit 5', () => {
  const guard = walkGuard({ stopped: () => 'HTTP 429 from the demo', spins: () => 1 });
  assert.throws(guard, (error) => error instanceof WalkStop && error.exitCode === 5 && /HTTP 429 /.test(error.message));
});

test('another client taking the demo stops the walk at once, with exit 4', () => {
  const guard = walkGuard({ stopped: () => null, spins: () => 1, kicked: () => true });
  assert.throws(guard, (error) => error instanceof WalkStop && error.exitCode === 4);
});

// capture() closes the device it was given when its run ends: the rotation is put back after that (seen live: the
// pictures of every phone job were lost to "Device is closed").
test('the phone stays open for the rotation to be put back after the capture let it go', async () => {
  let open = true;
  const sent = [];
  const phone = {
    shell: async (command) => {
      if (!open) throw new Error('Device is closed');
      sent.push(command);
      return Buffer.from(command.startsWith('settings get') ? '1' : '');
    },
    close: async () => { open = false; },
  };
  const captureRun = async ({ androidApi }) => {
    await (await androidApi.devices())[0].close();
    return { kicked: true };
  };
  const out = path.join(tmpdir(), `gallery_${process.pid}`);
  assert.equal(await main(['--page-url', 'http://127.0.0.1:1/', '--out', out, '--gallery', '--android', 'portrait'],
    { captureRun, androidApi: { devices: async () => [phone] } }), 4);
  assert.deepEqual(sent.slice(-2), ['settings put system user_rotation 1', 'settings put system accelerometer_rotation 1']);
  assert.equal(open, false);
});

const never = async () => assert.fail('the game was opened');
const ARGS = ['--page-url', 'http://127.0.0.1:1/', '--out', 'unused', '--gallery'];

test('a gallery without --viewport or --android is refused: the default is a touch Pixel 7', async () => {
  assert.equal(await main(ARGS, { captureRun: never }), 2);
});

test('two phones and no --serial: refused, not the first one taken', async () => {
  const androidApi = { devices: async () => [{ serial: () => 'A', close: async () => {} }, { serial: () => 'B', close: async () => {} }] };
  assert.equal(await main([...ARGS, '--android', 'portrait'], { captureRun: never, androidApi }), 2);
});
