/*
 * Zigbee Firmware Monitor card for Home Assistant.
 *
 * Comes with the Zigbee Firmware Monitor integration, which loads it on every dashboard: no resource has to be added.
 * It asks the integration for its overview (the zigbee_firmware_monitor.get_overview action) every minute while the
 * card is on screen, every 15 seconds while an update runs, and right after an update entity changed.
 *
 *   type: custom:zigbee-firmware-monitor-card
 *   title: Zigbee firmware   (optional; empty hides it)
 *   filter: attention | all  (optional) which devices to start with
 *   max_items: 10            (optional) devices before "Show more"
 *   show_history: true       (optional) the last updates
 */

const VERSION = '0.2.2';
const DOMAIN = 'zigbee_firmware_monitor';
const POLL_SECONDS = 60;
const POLL_BUSY_SECONDS = 15;
const SOON_MS = 1000;

const STRINGS = {
  en: {
    title: 'Zigbee firmware',
    f_updates: 'Updates',
    f_blocked: 'Blocked',
    f_no_info: 'No information',
    f_good: 'Up to date',
    f_all: 'All',
    s_installing: 'Installing',
    s_offline: 'Offline',
    s_blocked: 'Blocked',
    s_update_available: 'Update available',
    s_skipped: 'Skipped',
    s_up_to_date: 'Up to date',
    s_other_list: 'Newer firmware exists',
    s_nothing_newer: 'Nothing newer known',
    s_not_listed: 'Not in any list',
    s_waiting: 'Not reported yet',
    s_unknown: 'Unknown',
    w_offline: 'The device cannot be reached, so its firmware cannot be checked or updated.',
    w_bricks: 'The new firmware for this type is known to break devices. ZHA holds it back on purpose, and so does this card.',
    w_safety: 'A safety device. An update can change how the alarm works, so it is never updated.',
    w_user: 'You chose to never update this device.',
    w_update_available: 'ZHA has new firmware ready. Nothing happens until you install it.',
    a_planned: 'ZHA has new firmware ready. It is planned for the next automatic round, if there is time.',
    a_sleeps: 'ZHA has new firmware ready. It is not installed by itself: this device has a battery and sleeps. Install it by hand.',
    a_tried: 'It did not work in the last automatic round. It is tried again in the next one.',
    a_gave_up: 'It did not work three nights in a row, so it is no longer tried. Install it by hand.',
    a_too_long: 'This takes longer than the time for automatic updates. Install it by hand.',
    a_battery_low: 'ZHA has new firmware ready.',
    tl_label: 'The steps of this update',
    tl_before: 'Before',
    tl_now: 'Now',
    tl_tonight: 'Tonight',
    tl_round: 'At {from}',
    tl_soon: 'Soon',
    tl_busy: 'Busy',
    tl_this: 'This update',
    tl_next: 'Next',
    tl_new: 'New',
    tl_from: 'From {date}',
    tl_then: 'After that',
    next_step: 'Next step',
    step_of: 'step 1 of {n}',
    notes_link: 'Release notes',
    notes_maker: 'Release notes of the maker',
    notes_find: 'Look for {find} on that page.',
    d_notes: 'Release',
    w_skipped: 'You skipped this version in Home Assistant. The next version shows up again.',
    w_up_to_date: 'The device runs the newest firmware ZHA knows.',
    w_other_list: 'The community list has newer firmware, but ZHA does not use that list for this brand.',
    w_nothing_newer: 'The community list knows this device, but has nothing newer for it.',
    w_not_listed: 'The maker does not publish firmware for this device in a list ZHA or the community uses. That cannot be fixed from here.',
    w_waiting: 'The device has not told yet which firmware it needs. A device on a battery does so when it wakes up.',
    w_unknown: 'ZHA found nothing, and the community list could not be read or is switched off.',
    w_community: 'The community list also has {version}. ZHA follows the list of the maker.',
    w_battery_low: 'The battery is too low for an update ({battery}%). Replace it first; at least {min}% is needed.',
    install: 'Install',
    block: 'Never update',
    unblock: 'Allow updates',
    open_device: 'Open device',
    more: 'Show more ({n})',
    none_updates: 'No updates waiting.',
    none: 'No devices here.',
    check: 'Check now',
    checking: 'The devices are asked now. Answers come in over the next minutes; a device on a battery answers when it wakes up.',
    d_version: 'Now',
    d_target: 'New',
    d_model: 'Model',
    d_battery: 'Battery',
    d_room: 'Room',
    p_starting: 'Waiting for the device',
    p_running: '{pct}%',
    p_verifying: 'Sent; the device restarts',
    p_wake: 'Press a button on the device now, so it wakes up.',
    p_keep_battery: 'Leave the battery in and do not restart Home Assistant.',
    p_keep_mains: 'Leave the power on and do not restart Home Assistant.',
    p_left: 'about {time} to go',
    p_measuring: 'measuring how long it takes',
    dlg_title: 'Install firmware on {name}?',
    dlg_mains: 'Leave the power on until it is done. It can take from ten minutes to a few hours.',
    dlg_battery: 'Press a button on the device first, then Install right away. It can take one to two hours. Leave the battery in.',
    dlg_risk: 'Do not restart Home Assistant meanwhile. In rare cases an update breaks a device or changes how it works, and you cannot always go back.',
    cancel: 'Cancel',
    auto: 'Automatic updates',
    auto_off: 'Off. You can let updates install by themselves at night.',
    auto_set: 'Set up',
    auto_next: 'Next round: {day}, {from}–{until}.',
    auto_open: 'Busy until {until}.',
    auto_running: 'Now: {name}.',
    auto_devices: 'Planned: {names}.',
    auto_none: 'Nothing planned.',
    auto_more: '{names} and {n} more',
    auto_restart: 'Home Assistant still has to restart to finish an update.',
    u_tried: 'did not work, next try in the next round',
    u_gave_up: 'did not work three times',
    by_itself: 'automatic',
    history: 'Last updates',
    h_ok: '{to} installed in {time}',
    h_not_started: 'did not respond',
    h_stopped: 'stopped at {pct}%',
    h_not_confirmed: 'new version not confirmed yet',
    h_restart: 'Home Assistant restarted',
    failed: 'That did not work: {error}',
    list_error: 'The community list could not be read, so some reasons are missing.',
    details_error: 'ZHA does not share its details in this Home Assistant version, so some reasons are missing.',
    not_found: 'Zigbee Firmware Monitor was not found. Add the integration first.',
    loading: 'Reading ZHA…',
    hour: 'h',
    minute: 'min',
    cfg_title: 'Title',
    cfg_filter: 'Start with',
    cfg_max_items: 'Devices before "Show more"',
    cfg_show_history: 'Last updates',
    cfg_attention: 'Updates, if there are any',
  },
  nl: {
    title: 'Zigbee-firmware',
    f_updates: 'Updates',
    f_blocked: 'Geblokkeerd',
    f_no_info: 'Geen informatie',
    f_good: 'Up-to-date',
    f_all: 'Alles',
    s_installing: 'Wordt geïnstalleerd',
    s_offline: 'Onbereikbaar',
    s_blocked: 'Geblokkeerd',
    s_update_available: 'Update beschikbaar',
    s_skipped: 'Overgeslagen',
    s_up_to_date: 'Up-to-date',
    s_other_list: 'Er bestaat nieuwere firmware',
    s_nothing_newer: 'Niets nieuwers bekend',
    s_not_listed: 'In geen enkele lijst',
    s_waiting: 'Nog niet gemeld',
    s_unknown: 'Onbekend',
    w_offline: 'Het apparaat is niet bereikbaar. De firmware kan dus niet gecontroleerd of bijgewerkt worden.',
    w_bricks: 'Van de nieuwe firmware voor dit type is bekend dat apparaten ervan kapotgaan. ZHA houdt hem bewust tegen, en deze kaart ook.',
    w_safety: 'Een veiligheidsapparaat. Een update kan veranderen hoe het alarm werkt, dus het wordt nooit bijgewerkt.',
    w_user: 'Je hebt gekozen om dit apparaat nooit bij te werken.',
    w_update_available: 'ZHA heeft nieuwe firmware klaarstaan. Er gebeurt niets tot je hem installeert.',
    a_planned: 'ZHA heeft nieuwe firmware klaarstaan. Hij staat gepland voor de volgende automatische ronde, als er tijd genoeg is.',
    a_sleeps: 'ZHA heeft nieuwe firmware klaarstaan. Dit gaat niet vanzelf: het apparaat heeft een batterij en slaapt. Installeer hem met de hand.',
    a_tried: 'In de laatste automatische ronde lukte het niet. In de volgende ronde wordt het opnieuw geprobeerd.',
    a_gave_up: 'Het lukte drie nachten achter elkaar niet, dus het wordt niet meer geprobeerd. Installeer hem met de hand.',
    a_too_long: 'Dit duurt langer dan de tijd voor automatisch bijwerken. Installeer hem met de hand.',
    a_battery_low: 'ZHA heeft nieuwe firmware klaarstaan.',
    tl_label: 'De stappen van deze update',
    tl_before: 'Eerst',
    tl_now: 'Nu',
    tl_tonight: 'Vannacht',
    tl_round: 'Om {from}',
    tl_soon: 'Straks',
    tl_busy: 'Bezig',
    tl_this: 'Deze update',
    tl_next: 'Volgende',
    tl_new: 'Nieuw',
    tl_from: 'Vanaf {date}',
    tl_then: 'Daarna',
    next_step: 'Volgende stap',
    step_of: 'stap 1 van {n}',
    notes_link: 'Release notes',
    notes_maker: 'Release notes van de maker',
    notes_find: 'Zoek op die pagina naar {find}.',
    d_notes: 'Release',
    w_skipped: 'Je hebt deze versie overgeslagen in Home Assistant. De volgende versie verschijnt weer.',
    w_up_to_date: 'Het apparaat heeft de nieuwste firmware die ZHA kent.',
    w_other_list: 'De community-lijst heeft nieuwere firmware, maar ZHA gebruikt die lijst niet voor dit merk.',
    w_nothing_newer: 'De community-lijst kent dit apparaat, maar heeft er niets nieuwers voor.',
    w_not_listed: 'De maker zet geen firmware voor dit apparaat in een lijst die ZHA of de community gebruikt. Dat is hier niet op te lossen.',
    w_waiting: 'Het apparaat heeft nog niet gemeld welke firmware het nodig heeft. Een apparaat op batterij doet dat als het wakker wordt.',
    w_unknown: 'ZHA vond niets, en de community-lijst was niet te lezen of staat uit.',
    w_community: 'De community-lijst heeft ook {version}. ZHA volgt de lijst van de maker.',
    w_battery_low: 'De batterij is te leeg voor een update ({battery}%). Vervang die eerst; er is minstens {min}% nodig.',
    install: 'Installeren',
    block: 'Nooit bijwerken',
    unblock: 'Updates toestaan',
    open_device: 'Apparaat openen',
    more: 'Meer tonen ({n})',
    none_updates: 'Er wachten geen updates.',
    none: 'Geen apparaten.',
    check: 'Nu controleren',
    checking: 'De apparaten worden nu gevraagd. De antwoorden komen in de komende minuten; een apparaat op batterij antwoordt als het wakker wordt.',
    d_version: 'Nu',
    d_target: 'Nieuw',
    d_model: 'Model',
    d_battery: 'Batterij',
    d_room: 'Ruimte',
    p_starting: 'Wacht op het apparaat',
    p_running: '{pct}%',
    p_verifying: 'Verstuurd; het apparaat start opnieuw',
    p_wake: 'Druk nu op een knop van het apparaat, zodat het wakker wordt.',
    p_keep_battery: 'Laat de batterij erin en herstart Home Assistant niet.',
    p_keep_mains: 'Laat de stroom erop en herstart Home Assistant niet.',
    p_left: 'nog ongeveer {time}',
    p_measuring: 'meet hoelang het duurt',
    dlg_title: 'Firmware installeren op {name}?',
    dlg_mains: 'Laat de stroom erop tot hij klaar is. Het kan tien minuten tot een paar uur duren.',
    dlg_battery: 'Druk eerst op een knop van het apparaat en dan meteen op Installeren. Het kan één tot twee uur duren. Laat de batterij erin.',
    dlg_risk: 'Herstart Home Assistant intussen niet. In zeldzame gevallen maakt een update een apparaat kapot of werkt het daarna anders, en terug kan niet altijd.',
    cancel: 'Annuleren',
    auto: 'Automatisch bijwerken',
    auto_off: 'Uit. Je kunt updates ’s nachts vanzelf laten installeren.',
    auto_set: 'Instellen',
    auto_next: 'Volgende ronde: {day}, {from}–{until}.',
    auto_open: 'Bezig tot {until}.',
    auto_running: 'Nu: {name}.',
    auto_devices: 'Gepland: {names}.',
    auto_none: 'Er staat niets gepland.',
    auto_more: '{names} en nog {n}',
    auto_restart: 'Home Assistant moet nog herstarten om een update af te maken.',
    u_tried: 'lukte niet, nieuwe poging in de volgende ronde',
    u_gave_up: 'lukte drie keer niet',
    by_itself: 'automatisch',
    history: 'Laatste updates',
    h_ok: '{to} geïnstalleerd in {time}',
    h_not_started: 'reageerde niet',
    h_stopped: 'gestopt bij {pct}%',
    h_not_confirmed: 'nieuwe versie nog niet bevestigd',
    h_restart: 'Home Assistant is herstart',
    failed: 'Dat lukte niet: {error}',
    list_error: 'De community-lijst was niet te lezen, dus sommige redenen ontbreken.',
    details_error: 'ZHA geeft zijn details niet in deze versie van Home Assistant, dus sommige redenen ontbreken.',
    not_found: 'Zigbee Firmware Monitor is niet gevonden. Voeg eerst de integratie toe.',
    loading: 'ZHA wordt gelezen…',
    hour: 'uur',
    minute: 'min',
    cfg_title: 'Titel',
    cfg_filter: 'Begin met',
    cfg_max_items: 'Apparaten voor "Meer tonen"',
    cfg_show_history: 'Laatste updates',
    cfg_attention: 'Updates, als die er zijn',
  },
};

const FILTERS = {
  updates: ['installing', 'update_available', 'other_list', 'skipped'],
  blocked: ['blocked'],
  no_info: ['waiting', 'unknown', 'not_listed', 'offline'],
  good: ['up_to_date', 'nothing_newer'],
  all: null,
};

const DOTS = { installing: 'busy', update_available: 'new', other_list: 'new', up_to_date: 'ok', nothing_newer: 'ok', offline: 'bad', blocked: 'lock' };

function strings(lang) {
  const base = String(lang || 'en').toLowerCase().split('-')[0];
  return { ...STRINGS.en, ...(STRINGS[base] || {}) };
}

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
}

function fill(text, values) {
  return String(text).replace(/\{(\w+)\}/g, (_, key) => (values[key] ?? ''));
}

const ICONS = {
  refresh: 'M17.65,6.35C16.2,4.9 14.21,4 12,4A8,8 0 0,0 4,12A8,8 0 0,0 12,20C15.73,20 18.84,17.45 19.73,14H17.65C16.83,16.33 14.61,18 12,18A6,6 0 0,1 6,12A6,6 0 0,1 12,6C13.66,6 15.14,6.69 16.22,7.78L13,11H20V4L17.65,6.35Z',
  check: 'M21,7L9,19L3.5,13.5L4.91,12.09L9,16.17L19.59,5.59L21,7Z',
  lock: 'M12,17A2,2 0 0,0 14,15C14,13.89 13.1,13 12,13A2,2 0 0,0 10,15A2,2 0 0,0 12,17M18,8A2,2 0 0,1 20,10V20A2,2 0 0,1 18,22H6A2,2 0 0,1 4,20V10C4,8.89 4.9,8 6,8H7V6A5,5 0 0,1 12,1A5,5 0 0,1 17,6V8H18M12,3A3,3 0 0,0 9,6V8H15V6A3,3 0 0,0 12,3Z',
};

function icon(path, size = 20) {
  return `<svg viewBox="0 0 24 24" width="${size}" height="${size}" aria-hidden="true"><path fill="currentColor" d="${path}"/></svg>`;
}

const CSS = `
  :host { display: block; }
  ha-card { overflow: hidden; }
  .wrap { padding: 12px 16px; display: flex; flex-direction: column; gap: 12px; }
  .wrap > div:empty { display: none; }
  .head { display: flex; align-items: center; gap: 8px; min-height: 32px; }
  .head h2 { margin: 0; font-size: 20px; font-weight: 500; flex: 1; }
  .icon-btn { border: none; background: none; border-radius: 50%; width: 36px; height: 36px; padding: 0; cursor: pointer;
    display: grid; place-items: center; color: var(--secondary-text-color); flex: none; }
  .icon-btn:hover { background: color-mix(in srgb, var(--primary-text-color) 8%, transparent); }
  .icon-btn:focus-visible, .chip:focus-visible, .row-main:focus-visible, .btn:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 1px; }
  .icon-btn[disabled] { opacity: 0.4; cursor: default; }
  .note { font-size: 13px; color: var(--secondary-text-color); }
  .run { border-radius: 12px; padding: 10px 12px; background: color-mix(in srgb, var(--primary-color) 12%, transparent); display: flex; flex-direction: column; gap: 6px; }
  .run + .run { margin-top: 8px; }
  .run .line { display: flex; gap: 8px; align-items: baseline; font-size: 15px; font-weight: 500; }
  .run .line span:first-child { flex: 1; min-width: 0; overflow-wrap: anywhere; }
  .bar { height: 8px; border-radius: 4px; background: color-mix(in srgb, var(--primary-text-color) 12%, transparent); overflow: hidden; }
  .bar i { display: block; height: 100%; min-width: 4px; border-radius: 4px; background: var(--primary-color); transition: width .5s; }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; }
  .chip { border: 1px solid var(--divider-color); border-radius: 999px; padding: 4px 12px; min-height: 32px; font: inherit;
    font-size: 13px; background: none; color: var(--primary-text-color); cursor: pointer; }
  .chip[aria-pressed="true"] { background: color-mix(in srgb, var(--primary-color) 14%, transparent); border-color: var(--primary-color); }
  .chip .n { color: var(--secondary-text-color); margin-left: 4px; }
  .btn { border: 1px solid var(--divider-color); background: var(--card-background-color, transparent); color: var(--primary-text-color);
    border-radius: 999px; padding: 4px 12px; min-height: 32px; font: inherit; font-size: 13px; cursor: pointer; flex: none; }
  .btn.primary { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: var(--primary-color); }
  .btn[disabled] { opacity: 0.5; cursor: default; }
  .list { display: flex; flex-direction: column; }
  .row { border-top: 1px solid var(--divider-color); }
  .row:first-child { border-top: none; }
  .row-line { display: flex; align-items: center; gap: 8px; }
  .row-main { flex: 1; min-width: 0; display: flex; align-items: center; gap: 10px; padding: 8px 0; background: none; border: none;
    color: inherit; font: inherit; text-align: left; cursor: pointer; }
  .row-text { min-width: 0; flex: 1; }
  .name { font-size: 15px; font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .meta { font-size: 13px; color: var(--secondary-text-color); line-height: 1.35; overflow-wrap: anywhere; }
  .dot { width: 10px; height: 10px; border-radius: 50%; flex: none; margin: 0 3px; background: var(--disabled-text-color, #9e9e9e); }
  .dot.new, .dot.busy { background: var(--primary-color); }
  .dot.ok { background: var(--success-color, #43a047); }
  .dot.bad { background: var(--error-color, #db4437); }
  .dot.lock { background: none; width: 16px; height: 16px; margin: 0; color: var(--secondary-text-color); }
  .detail { padding: 0 0 12px 26px; display: flex; flex-direction: column; gap: 8px; }
  .detail p { margin: 0; font-size: 14px; line-height: 1.4; }
  .detail dl { margin: 0; display: grid; grid-template-columns: max-content 1fr; column-gap: 12px; row-gap: 2px; font-size: 13px; }
  .detail dt { color: var(--secondary-text-color); }
  .detail dd { margin: 0; overflow-wrap: anywhere; }
  .steps { list-style: none; display: flex; margin: 4px 0; padding: 0; max-width: 420px; }
  .steps li { flex: 1; min-width: 0; position: relative; text-align: center; font-size: 13px; line-height: 1.4; color: var(--secondary-text-color); }
  .steps li:not(:last-child)::after { content: ''; position: absolute; top: 8px; left: 50%; width: 100%; height: 2px; background: var(--disabled-text-color, #9e9e9e); }
  .steps li.done:not(:last-child)::after { background: var(--primary-color); }
  .steps i { position: relative; z-index: 1; display: grid; place-items: center; width: 18px; height: 18px; box-sizing: border-box; margin: 0 auto 6px;
    border-radius: 50%; border: 2px solid var(--disabled-text-color, #9e9e9e); background: var(--card-background-color, #fff); }
  .steps .done i, .steps .now i { background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color, #fff); }
  .steps b { display: block; font-weight: 400; color: var(--primary-text-color); }
  .steps .now b { font-weight: 500; }
  .steps span { display: block; font-size: 12px; overflow-wrap: anywhere; }
  .detail .actions { display: flex; flex-wrap: wrap; gap: 6px; }
  .empty { font-size: 14px; color: var(--secondary-text-color); padding: 6px 0; }
  .more { align-self: flex-start; margin-top: 4px; }
  .history h3, .auto h3 { margin: 0 0 4px; font-size: 14px; font-weight: 500; color: var(--secondary-text-color); }
  .history div, .auto div { font-size: 13px; padding: 2px 0; line-height: 1.4; overflow-wrap: anywhere; }
  .auto .steps { margin: 6px 0 10px; }
  .auto .soft { color: var(--secondary-text-color); }
  .auto .soft b { font-weight: 500; color: var(--primary-text-color); }
  a { color: var(--primary-color); }
  a:focus-visible, .text-btn:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; border-radius: 4px; }
  .text-btn { border: none; background: none; padding: 0; font: inherit; color: var(--primary-color); text-decoration: underline; cursor: pointer; }
  .history .bad { color: var(--error-color, #db4437); }
  .history time { color: var(--secondary-text-color); }
  dialog { border: none; border-radius: 16px; padding: 20px; max-width: 380px; width: calc(100% - 48px); box-sizing: border-box;
    background: var(--card-background-color, #fff); color: var(--primary-text-color); box-shadow: 0 4px 24px rgba(0,0,0,.3); }
  dialog::backdrop { background: rgba(0, 0, 0, 0.4); }
  dialog h3 { margin: 0 0 8px; font-size: 18px; font-weight: 500; overflow-wrap: anywhere; }
  dialog p { margin: 0 0 10px; font-size: 14px; line-height: 1.4; }
  dialog .steps { margin: 12px 0 14px; }
  dialog .buttons { display: flex; justify-content: flex-end; gap: 8px; margin-top: 16px; }
`;

class ZigbeeFirmwareMonitorCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: 'open' });
    this._config = {};
    this._data = null;
    this._error = null;
    this._note = null;
    this._filter = null;
    this._open = null;
    this._all = false;
    this._busy = new Set();
    this._timer = null;
    this._soonTimer = null;
    this._watched = [];
    this._dialogDevice = null;
    this.shadowRoot.innerHTML = `<style>${CSS}</style>
      <ha-card><div class="wrap"><div class="head"></div><div class="runs"></div><div class="note top" role="status"></div>
        <div class="chips"></div><div class="list"></div><div class="auto"></div><div class="history"></div><div class="note foot"></div></div></ha-card>
      <dialog><form method="dialog"><h3></h3><div class="text"></div><div class="buttons">
        <button class="btn" value="cancel" type="submit"></button><button class="btn primary" value="install" type="submit"></button></div></form></dialog>`;
    const find = (selector) => this.shadowRoot.querySelector(selector);
    this._el = { head: find('.head'), runs: find('.runs'), note: find('.top'), chips: find('.chips'), list: find('.list'),
      auto: find('.auto'), history: find('.history'), foot: find('.foot'), dialog: find('dialog') };
    this.shadowRoot.addEventListener('click', (event) => this._onClick(event));
    this._el.dialog.addEventListener('close', () => this._onDialogClose());
  }

  static getStubConfig() {
    return {};
  }

  static getConfigForm() {
    const lang = document.querySelector('home-assistant')?.hass?.locale?.language || document.documentElement.lang || navigator.language;
    const t = strings(lang);
    return {
      schema: [
        { name: 'title', default: t.title, selector: { text: {} } },
        { type: 'grid', name: '', schema: [
          { name: 'filter', default: 'attention', selector: { select: { mode: 'dropdown', options: [
            { value: 'attention', label: t.cfg_attention }, { value: 'all', label: t.f_all }] } } },
          { name: 'max_items', default: 10, selector: { number: { min: 3, max: 100, mode: 'box' } } },
          { name: 'show_history', default: true, selector: { boolean: {} } },
        ] },
      ],
      computeLabel: (schema) => t[`cfg_${schema.name}`] || schema.name,
    };
  }

  setConfig(config) {
    this._config = { ...(config || {}) };
    this._filter = this._config.filter === 'all' ? 'all' : null;
    this._render();
  }

  set hass(hass) {
    const old = this._hass;
    const first = !old;
    this._hass = hass;
    this._lang = hass?.locale?.language || hass?.language || 'en';
    this._t = strings(this._lang);
    if (first) {
      this._render();
      this._load();
    } else if (this._watched.some((id) => old.states?.[id] !== hass.states?.[id])) {
      this._soon();
    }
  }

  /* An update entity changed: show it now, not at the next minute. */
  _soon() {
    if (this._soonTimer || !this.isConnected) return;
    this._soonTimer = setTimeout(() => {
      this._soonTimer = null;
      this._load(true);
    }, SOON_MS);
  }

  connectedCallback() {
    this._schedule();
    if (this._hass && this._data) this._load();
  }

  disconnectedCallback() {
    clearTimeout(this._timer);
    clearTimeout(this._soonTimer);
    this._timer = this._soonTimer = null;
  }

  getCardSize() {
    return 7;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: 'auto' };
  }

  _schedule() {
    clearTimeout(this._timer);
    if (!this.isConnected) return;
    const seconds = this._data?.installs?.length ? POLL_BUSY_SECONDS : POLL_SECONDS;
    this._timer = setTimeout(() => {
      if (document.visibilityState === 'visible') this._load();
      else this._schedule();
    }, seconds * 1000);
  }

  async _call(service, data, response = false) {
    const message = { type: 'call_service', domain: DOMAIN, service, service_data: data || {} };
    if (response) message.return_response = true;
    const result = await this._hass.callWS(message);
    return result?.response;
  }

  async _load(again = false) {
    if (!this._hass) return;
    if (this._loading) {
      if (again) this._soon();
      return;
    }
    this._loading = true;
    try {
      const data = await this._call('get_overview', {}, true);
      this._data = data?.ready ? data : null;
      this._watched = this._data ? [...this._data.devices, ...(this._data.automatic?.software || [])].map((item) => item.entity_id) : [];
      this._error = null;
    } catch (err) {
      this._error = err?.code === 'not_found' || err?.code === 'service_not_found' ? this._t.not_found : fill(this._t.failed, { error: err?.message || err });
    } finally {
      this._loading = false;
    }
    this._render();
    this._schedule();
  }

  async _act(key, service, data, note) {
    if (this._busy.has(key)) return;
    this._busy.add(key);
    this._note = null;
    this._render();
    try {
      await this._call(service, data);
      this._note = note || null;
    } catch (err) {
      this._note = fill(this._t.failed, { error: err?.message || err });
    } finally {
      this._busy.delete(key);
    }
    this._render();
    await this._load();
  }

  _duration(seconds) {
    const minutes = Math.max(1, Math.round(seconds / 60));
    const hours = Math.floor(minutes / 60);
    const rest = minutes % 60;
    const t = this._t;
    if (!hours) return `${rest} ${t.minute}`;
    return rest ? `${hours} ${t.hour} ${rest} ${t.minute}` : `${hours} ${t.hour}`;
  }

  _date(iso) {
    return new Intl.DateTimeFormat(this._lang, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }).format(new Date(iso));
  }

  _shortDate(iso) {
    return new Intl.DateTimeFormat(this._lang, { day: 'numeric', month: 'short' }).format(new Date(iso));
  }

  _day(iso) {
    return new Intl.DateTimeFormat(this._lang, { weekday: 'long', day: 'numeric', month: 'short' }).format(new Date(iso));
  }

  _link(url, label) {
    return /^https?:\/\//.test(url || '') ? `<a data-link="${esc(url)}" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(label)}</a>` : '';
  }

  get _isAdmin() {
    return this._hass?.user?.is_admin !== false;
  }

  _current() {
    if (this._filter) return this._filter;
    return this._data?.devices.some((d) => FILTERS.updates.includes(d.status)) ? 'updates' : 'all';
  }

  /* Draws everything again and gives the focus back to the button that had it. */
  _render() {
    const set = this.shadowRoot.activeElement?.dataset;
    const [key] = Object.keys(set || {});
    const value = key && set[key];
    this._draw();
    if (key) this._focus(key, value);
  }

  _draw() {
    const t = this._t;
    if (!t) return;
    const el = this._el;
    const title = this._config.title ?? t.title;
    el.head.innerHTML = `<h2>${esc(title)}</h2>${this._isAdmin ? `<button class="icon-btn" data-act="check" title="${esc(t.check)}" aria-label="${esc(t.check)}"
      ${this._busy.has('check') ? 'disabled' : ''}>${icon(ICONS.refresh)}</button>` : ''}`;
    const data = this._data;
    el.note.textContent = this._error || this._note || (data ? '' : t.loading);
    if (!data) {
      for (const part of ['runs', 'chips', 'list', 'auto', 'history', 'foot']) el[part].innerHTML = '';
      return;
    }
    el.runs.innerHTML = data.installs.map((run) => this._run(run)).join('');
    const current = this._current();
    const count = (key) => (FILTERS[key] ? data.devices.filter((d) => FILTERS[key].includes(d.status)).length : data.devices.length);
    el.chips.innerHTML = Object.keys(FILTERS).map((key) => `<button class="chip" data-filter="${key}" aria-pressed="${key === current}">${esc(t[`f_${key}`])}<span class="n">${count(key)}</span></button>`).join('');
    this._renderList(current);
    el.auto.innerHTML = this._automatic(data.automatic);
    el.history.innerHTML = this._config.show_history === false || !data.history.length ? '' : `<h3>${esc(t.history)}</h3>${data.history.slice(0, 5).map((item) => this._historyRow(item)).join('')}`;
    el.foot.textContent = [data.details_read ? '' : t.details_error, data.list.used && data.list.error ? t.list_error : ''].filter(Boolean).join(' ');
  }

  _run(run) {
    const t = this._t;
    const pct = run.percentage === null ? 0 : Math.max(0, Math.min(100, run.percentage));
    const shown = new Intl.NumberFormat(this._lang, { maximumFractionDigits: pct < 10 ? 1 : 0 }).format(pct);
    const phase = run.phase === 'running' ? fill(t.p_running, { pct: shown }) : t[`p_${run.phase}`];
    const left = run.phase !== 'running' ? '' : run.remaining === null ? t.p_measuring : fill(t.p_left, { time: this._duration(run.remaining) });
    const hint = run.phase === 'starting' && run.mains !== true ? t.p_wake : run.mains === true ? t.p_keep_mains : t.p_keep_battery;
    return `<div class="run"><div class="line"><span>${esc(run.name)}</span><span>${esc(phase)}</span></div>
      <div class="bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(pct)}" aria-label="${esc(run.name)}"><i style="width:${pct}%"></i></div>
      <div class="note">${esc([left, hint].filter(Boolean).map((s) => s.charAt(0).toUpperCase() + s.slice(1)).join('. ').replace(/\.\.$/, '.'))}</div></div>`;
  }

  _automatic(plan) {
    const t = this._t;
    if (!plan) return '';
    if (!plan.enabled) {
      return this._isAdmin ? `<h3>${esc(t.auto)}</h3><div>${esc(t.auto_off)} <button class="text-btn" data-act="setup">${esc(t.auto_set)}</button></div>` : '';
    }
    const waiting = plan.software.filter((item) => ['planned', 'waiting', 'tried', 'gave_up'].includes(item.state));
    const names = plan.devices.length > 4 ? fill(t.auto_more, { names: plan.devices.slice(0, 3).join(', '), n: plan.devices.length - 3 }) : plan.devices.join(', ');
    const lines = [plan.open ? fill(t.auto_open, { until: plan.until }) : fill(t.auto_next, { day: this._day(plan.begins), from: plan.from, until: plan.until }),
      plan.running ? fill(t.auto_running, { name: plan.running }) : '', names ? fill(t.auto_devices, { names }) : waiting.length ? '' : t.auto_none];
    return `<h3>${esc(t.auto)}</h3><div>${esc(lines.filter(Boolean).join(' '))}</div>
      ${waiting.map((item) => this._software(item)).join('')}
      ${plan.restart_needed ? `<div>${esc(t.auto_restart)}</div>` : ''}`;
  }

  _historyRow(item) {
    const t = this._t;
    const text = item.ok ? fill(t.h_ok, { to: item.to, time: this._duration(item.seconds) })
      : fill(t[`h_${item.reason}`] || t.s_unknown, { pct: Math.round(item.percentage || 0) });
    return `<div><time>${esc(this._date(item.ended))}</time> · ${esc(item.name)}: <span class="${item.ok ? '' : 'bad'}">${esc(text)}</span>${item.auto ? ` · ${esc(t.by_itself)}` : ''}</div>`;
  }

  _renderList(current) {
    const t = this._t;
    const rows = this._data.devices.filter((d) => !FILTERS[current] || FILTERS[current].includes(d.status));
    const max = Math.max(3, Number(this._config.max_items) || 10);
    const shown = this._all ? rows : rows.slice(0, max);
    this._el.list.innerHTML = (shown.map((d) => this._row(d)).join('') || `<div class="empty">${esc(current === 'updates' ? t.none_updates : t.none)}</div>`)
      + (rows.length > shown.length ? `<button class="btn more" data-act="more">${esc(fill(t.more, { n: rows.length - shown.length }))}</button>` : '');
  }

  _row(d) {
    const t = this._t;
    const open = this._open === d.device_id;
    const dot = DOTS[d.status] || '';
    const versions = d.status === 'update_available' || d.status === 'other_list' || d.status === 'skipped' ? `→ ${d.target ?? '?'}` : d.installed;
    const install = d.status === 'update_available' && this._isAdmin;
    const label = d.follows && install ? t.next_step : t[`s_${d.status}`];
    const step = d.later?.length && !d.follows ? fill(t.step_of, { n: d.later.length + 1 }) : '';
    const busy = this._data.installs.length > 0 || this._busy.has(d.device_id);
    return `<div class="row"><div class="row-line">
      <button class="row-main" data-open="${esc(d.device_id)}" aria-expanded="${open}">
        <span class="dot ${dot}">${dot === 'lock' ? icon(ICONS.lock, 16) : ''}</span>
        <span class="row-text"><div class="name">${esc(d.name)}</div><div class="meta">${esc([label, versions, step].filter(Boolean).join(' · '))}</div></span></button>
      ${install ? `<button class="btn primary" data-install="${esc(d.device_id)}" ${busy || !d.can_install ? 'disabled' : ''}>${esc(t.install)}</button>` : ''}</div>
      ${open ? this._detail(d) : ''}</div>`;
  }

  /* A small timeline: the version it runs and the new one, or all versions when the maker (Philips Hue) works in steps. */
  _timeline(points) {
    return `<ol class="steps" aria-label="${esc(this._t.tl_label)}">${points.map(([kind, when, version]) => `<li class="${kind}" ${kind === 'now' ? 'aria-current="step"' : ''}>
      <i>${kind === 'done' ? icon(ICONS.check, 12) : ''}</i><b>${esc(when)}</b><span>${esc(version ?? '?')}</span></li>`).join('')}</ol>`;
  }

  _steps(d, next) {
    const t = this._t;
    if (!d.target || (d.status !== 'update_available' && d.status !== 'installing')) return '';
    return this._timeline([...(d.follows && d.previous ? [['done', t.tl_before, d.previous]] : []), ['now', t.tl_now, d.installed],
      ['', next || this._when(d), d.target], ...(d.later || []).map((version) => ['', t.tl_then, version])]);
  }

  _when(d) {
    const t = this._t;
    if (d.status === 'installing') return t.tl_busy;
    if (d.automatic === 'planned' && this._data.automatic?.enabled) return this._nextRound();
    return d.follows || d.later?.length ? t.tl_next : t.tl_new;
  }

  _nextRound() {
    const t = this._t;
    const plan = this._data.automatic;
    if (plan.open) return t.tl_soon;
    const hour = Number(plan.from.slice(0, 2));
    return hour >= 21 || hour < 6 ? t.tl_tonight : fill(t.tl_round, { from: plan.from });
  }

  /* An integration, app or other update that installs by itself. */
  _software(item) {
    const t = this._t;
    const when = this._data.automatic.running === item.name ? t.tl_busy : item.state === 'planned' ? this._nextRound()
      : item.state === 'waiting' && item.ready ? fill(t.tl_from, { date: this._shortDate(item.ready) }) : t.tl_new;
    return `<div class="soft"><b>${esc(item.name)}</b>${[t[`u_${item.state}`] ? esc(t[`u_${item.state}`]) : '', item.url ? this._link(item.url, t.notes_link) : '']
      .filter(Boolean).map((text) => ` · ${text}`).join('')}</div>${this._timeline([['now', t.tl_now, item.installed], ['', when, item.latest]])}`;
  }

  _notes(d) {
    const t = this._t;
    const link = d.target ? this._link(d.notes?.url, d.notes?.find ? t.notes_maker : t.notes_link) : '';
    if (!link) return '';
    return `<p>${link}${d.notes.find ? `. ${esc(fill(t.notes_find, { find: d.notes.find }))}` : ''}</p>`;
  }

  _detail(d) {
    const t = this._t;
    const why = d.status === 'offline' ? [t.w_offline, t[`w_${d.reason}`]] : [t[`a_${d.automatic}`] || t[`w_${d.reason}`] || t[`w_${d.status}`]];
    if (d.problem === 'battery_low') why.push(fill(t.w_battery_low, { battery: Math.round(d.battery), min: this._data.min_battery }));
    if (d.status === 'up_to_date' && d.community) why.push(fill(t.w_community, { version: d.community }));
    const steps = this._steps(d);
    const facts = [[t.d_version, steps ? null : d.installed], [t.d_target, steps || d.status === 'up_to_date' ? null : d.target], [t.d_notes, d.notes?.text], [t.d_model, [d.maker, d.model].filter(Boolean).join(' ')],
      [t.d_battery, d.battery === null ? null : `${Math.round(d.battery)}%`], [t.d_room, d.area]];
    const canBlock = this._isAdmin && d.reason !== 'bricks' && d.reason !== 'safety' && d.status !== 'installing';
    return `<div class="detail">${steps}${why.filter(Boolean).map((text) => `<p>${esc(text)}</p>`).join('')}${this._notes(d)}
      <dl>${facts.filter(([, value]) => value).map(([label, value]) => `<dt>${esc(label)}</dt><dd>${esc(value)}</dd>`).join('')}</dl>
      <div class="actions"><button class="btn" data-device="${esc(d.device_id)}">${esc(t.open_device)}</button>
      ${canBlock ? `<button class="btn" data-block="${esc(d.device_id)}" data-to="${!d.blocked_by_user}">${esc(d.blocked_by_user ? t.unblock : t.block)}</button>` : ''}</div></div>`;
  }

  _onClick(event) {
    const button = event.composedPath().find((node) => node instanceof HTMLButtonElement);
    if (!button || button.disabled || button.closest('dialog')) return;
    const set = button.dataset;
    if (set.act === 'check') this._act('check', 'check', {}, this._t.checking);
    else if (set.act === 'setup') this._openPage(`/config/integrations/integration/${DOMAIN}`);
    else if (set.act === 'more') { this._all = true; this._render(); }
    else if (set.filter) { this._filter = set.filter; this._all = false; this._open = null; this._render(); }
    else if (set.open) { this._open = this._open === set.open ? null : set.open; this._render(); }
    else if (set.install) this._ask(set.install);
    else if (set.block) this._act(set.block, 'set_blocked', { device_id: set.block, blocked: set.to === 'true' });
    else if (set.device) this._openPage(`/config/devices/device/${encodeURIComponent(set.device)}`);
  }

  _openPage(path) {
    history.pushState(null, '', path);
    window.dispatchEvent(new CustomEvent('location-changed', { detail: { replace: false } }));
  }

  _focus(kind, value) {
    this.shadowRoot.querySelector(`[data-${kind}="${CSS_ESCAPE(value)}"]`)?.focus();
  }

  _ask(deviceId) {
    const d = this._data?.devices.find((item) => item.device_id === deviceId);
    if (!d) return;
    const t = this._t;
    const dialog = this._el.dialog;
    this._dialogDevice = d;
    dialog.querySelector('h3').textContent = fill(t.dlg_title, { name: d.name });
    dialog.querySelector('.text').innerHTML = this._steps(d, t.tl_this)
      + [d.mains === true ? t.dlg_mains : t.dlg_battery, t.dlg_risk].map((text) => `<p>${esc(text)}</p>`).join('') + this._notes(d);
    const [cancel, install] = dialog.querySelectorAll('button');
    cancel.textContent = t.cancel;
    install.textContent = t.install;
    dialog.returnValue = '';
    dialog.showModal();
  }

  _onDialogClose() {
    const d = this._dialogDevice;
    this._dialogDevice = null;
    if (d && this._el.dialog.returnValue === 'install') this._act(d.device_id, 'install', { device_id: d.device_id });
  }
}

function CSS_ESCAPE(value) {
  return window.CSS?.escape ? window.CSS.escape(value) : String(value).replace(/["\\]/g, '\\$&');
}

if (!customElements.get('zigbee-firmware-monitor-card')) {
  customElements.define('zigbee-firmware-monitor-card', ZigbeeFirmwareMonitorCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: 'zigbee-firmware-monitor-card',
    name: 'Zigbee Firmware Monitor',
    description: 'The firmware of your Zigbee devices, with the reason when there is nothing to update.',
    preview: false,
    documentationURL: 'https://github.com/MrTypicalR/ha-zigbee-firmware-monitor',
  });
  console.info(`%c ZIGBEE-FIRMWARE-MONITOR %c ${VERSION} `, 'background:#1C7ED6;color:#fff', 'background:#eee;color:#333');
}
