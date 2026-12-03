'use strict';
// Removes every pad whose last revision is older than ep_ffmuc_expire.delay seconds (default 24 h),
// checked every `interval` seconds and at start. Pads with a connected client are kept.
// Pad content is not archived and pad names are not logged, only counts.

const log4js = require('ep_etherpad-lite/node_modules/log4js');
const padManager = require('ep_etherpad-lite/node/db/PadManager');
const padMessageHandler = require('ep_etherpad-lite/node/handler/PadMessageHandler');
const settings = require('ep_etherpad-lite/node/utils/Settings');

const logger = log4js.getLogger('ep_ffmuc_expire');
const cfg = settings.ep_ffmuc_expire || {};
const delayMs = (Number(cfg.delay) || 86400) * 1000;
const intervalMs = (Number(cfg.interval) || 600) * 1000;
let timer = null;

const sweep = async () => {
  let removed = 0;
  try {
    const open = new Set(Object.values(padMessageHandler.sessioninfos).map((s) => s.padId));
    const {padIDs} = await padManager.listAllPads();
    for (const padId of padIDs) {
      if (open.has(padId)) continue;
      const pad = await padManager.getPad(padId);
      const last = await pad.getLastEdit();
      if (typeof last !== 'number' || Date.now() - last <= delayMs) continue;
      await pad.remove();
      removed++;
    }
    logger.info(`sweep done: ${removed} of ${padIDs.length} pads removed`);
  } catch (err) {
    logger.error(`sweep failed: ${err && err.message}`);
  }
};

exports.start = (hookName, args, cb) => {
  if (timer == null) {
    sweep();
    timer = setInterval(sweep, intervalMs);
    timer.unref();
  }
  if (cb) cb();
};

exports.stop = async () => {
  if (timer != null) clearInterval(timer);
  timer = null;
};
