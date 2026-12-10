// Single-axis inspection clutch. The bridge integrates sensor time on the device axes.
export class LocateClutch {
  constructor() { this.angle = 0; this.release(); }
  release() { this.key = null; this.armed = false; this.last = null; }
  listen() { this.release(); this.armed = true; }
  update(s, role, wallMs) {
    const d = s?.roles?.[role], travel = d?.integratedDeg;
    const transit = wallMs - s?.sentEpochMs;
    const valid = s?.version === 1 && s.source === "ble" && typeof s.bridgeId === "string"
      && s.bridgeId.length > 0 && Number.isSafeInteger(s.sentEpochMs)
      && transit >= 0 && d?.state === "fresh" && d.identityVerified === true
      && d.biasReady === true && /^[0-9a-f]{16}$/.test(d.chipId)
      && Number.isFinite(d.ageMs) && d.ageMs >= 0 && d.ageMs + transit <= 85
      && Number.isSafeInteger(d.session) && Number.isSafeInteger(d.integrationEpoch)
      && Number.isInteger(d.sequence) && d.sequence >= 0 && d.sequence < 65536
      && Array.isArray(travel) && travel.length === 3 && travel.every(Number.isFinite);
    if (!valid) { this.release(); return "Waiting for fresh calibrated Locate data"; }
    if (!this.armed) return "Ring ready · engage to turn";
    const key = [s.bridgeId,role,d.chipId,d.session,d.integrationEpoch].join("/");
    if (this.key === null) {
      this.key = key; this.zero = travel[2]; this.origin = this.angle;
    } else if (key !== this.key || (this.last !== null && ((d.sequence - this.last + 65536) % 65536) >= 32768)) {
      this.release(); return "Stream changed · engage again";
    }
    if (this.last !== d.sequence) this.angle = this.origin + travel[2] - this.zero;
    this.last = d.sequence;
    return "Tracking · ring Z turns the gearbox";
  }
}
