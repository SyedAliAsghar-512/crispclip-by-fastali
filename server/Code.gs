/**
 * CrispClip order sheet: a free backend on Google Apps Script.
 *
 * Orders from the app land in the "Orders" tab. You get an email for each one.
 * The Key Maker app (on your computer) approves an order, makes the key, and this
 * script emails the key to the buyer. Setup: see SETUP.md.
 *
 * Deploy: Deploy > New deployment > Web app, Execute as "Me", Who has access "Anyone".
 */

var ORDERS = 'Orders';
var SETTINGS = 'Settings';
var HEADERS = ['Order ID', 'Received', 'Status', 'Plan', 'Amount (PKR)', 'Name', 'Email', 'WhatsApp',
               'Payment ref', 'Machine ID', 'Current expiry', 'Screenshot', 'Key ID', 'Expires', 'Key',
               'Sent at', 'Note', 'App version'];
var PRICES = { monthly: 1000, lifetime: 10000 };
var PLAN_NAMES = { monthly: 'Monthly', lifetime: 'Lifetime' };
var MAX_PENDING_PER_COMPUTER = 3;

/** Run once from the editor (Run > setup). Creates the tabs and the admin token. */
function setup() {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var sheet = ss.getSheetByName(ORDERS) || ss.insertSheet(ORDERS);
  sheet.getRange(1, 1, 1, HEADERS.length).setValues([HEADERS]).setFontWeight('bold');
  sheet.setFrozenRows(1);
  var settings = ss.getSheetByName(SETTINGS) || ss.insertSheet(SETTINGS);
  var props = PropertiesService.getScriptProperties();
  var token = props.getProperty('ADMIN_TOKEN');
  if (!token) {
    token = Utilities.getUuid().replace(/-/g, '') + Utilities.getUuid().replace(/-/g, '');
    props.setProperty('ADMIN_TOKEN', token);
  }
  settings.getRange(1, 1, 4, 2).setValues([
    ['Admin token (paste into Key Maker > Settings)', token],
    ['Order emails go to', Session.getEffectiveUser().getEmail()],
    ['Payment screenshots folder', screenshotFolder_().getUrl()],
    ['Keep this tab private', 'Anyone with the token can send keys.']
  ]);
  return token;
}

function doGet() {
  return json_({ ok: true, service: 'CrispClip orders' });
}

function doPost(e) {
  var data;
  try {
    data = JSON.parse(e.postData.contents);
  } catch (err) {
    return json_({ ok: false, error: 'Bad request.' });
  }
  try {
    switch (data.action) {
      case 'submit': return json_(submit_(data));
      case 'status': return json_(status_(data));
      case 'list': checkToken_(data.token); return json_(list_(data));
      case 'deliver': checkToken_(data.token); return json_(deliver_(data));
      case 'reject': checkToken_(data.token); return json_(reject_(data));
      default: return json_({ ok: false, error: 'Unknown action.' });
    }
  } catch (err) {
    return json_({ ok: false, error: String((err && err.message) || err) });
  }
}

// ---------- public ----------

function submit_(d) {
  var name = clean_(d.name, 80), email = clean_(d.email, 120), phone = clean_(d.phone, 40);
  var ref = clean_(d.transaction_id, 80), machine = clean_(d.machine_id, 19).toUpperCase();
  var plan = String(d.plan || '');
  if (name.length < 2) throw new Error('Enter your name.');
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) throw new Error('Enter a valid email address.');
  if (!PRICES.hasOwnProperty(plan)) throw new Error('Unknown plan.');
  if (Number(d.amount) !== PRICES[plan]) throw new Error('The amount doesn\'t match the plan price.');
  if (!/^[0-9A-F]{4}(-[0-9A-F]{4}){3}$/.test(machine)) throw new Error('Invalid Machine ID.');
  if (!ref && !d.screenshot) throw new Error('Add the payment reference or a screenshot.');

  var lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    var sheet = orders_();
    var rows = sheet.getDataRange().getValues();
    var pending = 0;
    for (var i = 1; i < rows.length; i++) {
      if (rows[i][9] === machine && rows[i][2] === 'Pending') pending++;
    }
    if (pending >= MAX_PENDING_PER_COMPUTER) {
      throw new Error('You already have orders waiting. We\'ll email your key soon.');
    }
    var id = newOrderId_(rows);
    var shotUrl = '';
    if (d.screenshot) {
      var bytes = Utilities.base64Decode(String(d.screenshot));
      if (bytes.length > 5 * 1024 * 1024) throw new Error('The screenshot is larger than 5 MB.');
      var fileName = id + ' - ' + clean_(d.screenshot_name || 'screenshot', 60);
      shotUrl = screenshotFolder_().createFile(Utilities.newBlob(bytes, null, fileName)).getUrl();
    }
    // Text cells start with ' so the sheet never treats input as a formula or a number.
    sheet.appendRow([id, new Date(), 'Pending', plan, PRICES[plan], text_(name), text_(email), text_(phone),
                     text_(ref), text_(machine), text_(clean_(d.current_expiry, 10)), shotUrl, '', '', '', '', '',
                     text_(clean_(d.app_version, 12))]);
  } finally {
    lock.releaseLock();
  }
  MailApp.sendEmail(Session.getEffectiveUser().getEmail(),
    'New CrispClip order ' + id + ' (' + PLAN_NAMES[plan] + ', Rs ' + PRICES[plan] + ')',
    'Order: ' + id + '\nPlan: ' + PLAN_NAMES[plan] + ' (Rs ' + PRICES[plan] + ')\nName: ' + name +
    '\nEmail: ' + email + '\nWhatsApp: ' + phone + '\nPayment ref: ' + ref + '\nMachine ID: ' + machine +
    (shotUrl ? '\nScreenshot: ' + shotUrl : '') +
    '\n\nCheck the payment in your bank app, then approve it in CrispClip Key Maker.');
  return { ok: true, order_id: id };
}

function status_(d) {
  var found = find_(String(d.order_id || ''));
  if (!found || found.values[9] !== String(d.machine_id || '').toUpperCase()) {
    throw new Error('Order not found for this computer.');
  }
  var v = found.values;
  var status = v[2] === 'Sent' ? 'sent' : (v[2] === 'Rejected' ? 'rejected' : 'pending');
  return { ok: true, status: status, key: status === 'sent' ? v[14] : '', note: status === 'rejected' ? v[16] : '' };
}

// ---------- admin (Key Maker) ----------

function list_(d) {
  var rows = orders_().getDataRange().getValues();
  var out = [];
  for (var i = 1; i < rows.length; i++) {
    var r = rows[i];
    if (!d.include_done && r[2] !== 'Pending') continue;
    out.push({ order_id: r[0], received: r[1] instanceof Date ? r[1].toISOString() : String(r[1]), status: r[2],
               plan: r[3], amount: r[4], name: r[5], email: r[6], phone: r[7], transaction_id: r[8],
               machine_id: r[9], current_expiry: dateText_(r[10]), screenshot: r[11], key_id: r[12],
               expires: dateText_(r[13]), note: r[16] });
  }
  return { ok: true, orders: out };
}

function deliver_(d) {
  var found = find_(String(d.order_id || ''));
  if (!found) throw new Error('Order not found.');
  var v = found.values;
  var key = String(d.key || '');
  if (key.indexOf('CRISP-') !== 0) throw new Error('That isn\'t a CrispClip key.');
  var sheet = orders_();
  sheet.getRange(found.row, 3).setValue('Sent');
  sheet.getRange(found.row, 13, 1, 4).setValues([[text_(clean_(d.key_id, 12)), text_(clean_(d.expires, 10)),
                                                   text_(key), new Date()]]);
  var until = v[3] === 'lifetime' ? 'Never expires' : 'Valid until ' + String(d.expires || '');
  MailApp.sendEmail(v[6], 'Your CrispClip license key',
    'Hi ' + v[5] + ',\n\nThank you for buying CrispClip ' + PLAN_NAMES[v[3]] + '. ' + until + '.\n\n' +
    'Your license key:\n\n' + key + '\n\n' +
    'How to activate:\n' +
    '- Just open CrispClip: it activates automatically when it\'s online.\n' +
    '- Or: CrispClip > Buy License > I Have a Key > paste the key > Activate (no internet needed).\n\n' +
    'This key works on the computer with Machine ID ' + v[9] + '.\n\nOrder: ' + v[0] +
    '\n\nCrispClip By FastAli\nSoftware developed by Syed Ali Asghar');
  return { ok: true };
}

function reject_(d) {
  var found = find_(String(d.order_id || ''));
  if (!found) throw new Error('Order not found.');
  var note = clean_(d.note, 200);
  var sheet = orders_();
  sheet.getRange(found.row, 3).setValue('Rejected');
  sheet.getRange(found.row, 17).setValue(text_(note));
  var v = found.values;
  MailApp.sendEmail(v[6], 'About your CrispClip order ' + v[0],
    'Hi ' + v[5] + ',\n\nWe couldn\'t confirm the payment for order ' + v[0] + (note ? ': ' + note : '.') +
    '\n\nIf you have paid, reply to this email with your payment screenshot.\n\nCrispClip By FastAli');
  return { ok: true };
}

// ---------- helpers ----------

function orders_() {
  var sheet = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(ORDERS);
  if (!sheet) throw new Error('The Orders tab is missing. Run setup() in the script editor.');
  return sheet;
}

function find_(orderId) {
  if (!/^CC-[A-Z0-9]{6}$/.test(orderId)) return null;
  var rows = orders_().getDataRange().getValues();
  for (var i = 1; i < rows.length; i++) {
    if (rows[i][0] === orderId) return { row: i + 1, values: rows[i] };
  }
  return null;
}

function newOrderId_(rows) {
  var chars = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
  var existing = {};
  for (var i = 1; i < rows.length; i++) existing[rows[i][0]] = true;
  for (;;) {
    var id = 'CC-';
    for (var j = 0; j < 6; j++) id += chars.charAt(Math.floor(Math.random() * chars.length));
    if (!existing[id]) return id;
  }
}

function checkToken_(token) {
  var expected = PropertiesService.getScriptProperties().getProperty('ADMIN_TOKEN');
  if (!expected || String(token || '') !== expected) throw new Error('Not authorized.');
}

function screenshotFolder_() {
  var props = PropertiesService.getScriptProperties();
  var id = props.getProperty('SCREENSHOT_FOLDER');
  if (id) {
    try { return DriveApp.getFolderById(id); } catch (err) { /* recreate below */ }
  }
  var folder = DriveApp.createFolder('CrispClip payment screenshots');
  props.setProperty('SCREENSHOT_FOLDER', folder.getId());
  return folder;
}

function text_(value) {
  return value ? "'" + value : '';
}

function clean_(value, max) {
  return String(value == null ? '' : value).replace(/[\r\n\t]+/g, ' ').trim().slice(0, max);
}

function dateText_(value) {
  if (value instanceof Date) return Utilities.formatDate(value, 'UTC', 'yyyy-MM-dd');
  return String(value || '');
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
