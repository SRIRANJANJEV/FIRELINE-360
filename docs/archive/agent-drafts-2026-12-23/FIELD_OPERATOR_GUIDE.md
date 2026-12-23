# FIRELINE 360 - Field Operator Guide

**Project Version:** 1.0.0-rc.2
**Guide Version:** 1.0
**Target Audience:** Field Operators, Incident Responders
**Purpose:** Using FIRELINE 360 in field operations

---

## Overview

FIRELINE 360 provides offline-capable field mode for incident responders working in areas with limited or no connectivity. This guide covers field operations, incident verification, and evidence collection.

**Important:** FIRELINE 360 is decision-support software, not authoritative. Satellite detections are unverified thermal anomalies. ML predictions are probabilities, not confirmed fire forecasts.

---

## Getting Started

### Field Mode Access

Field mode is automatically available when:
- The server cannot be reached
- Offline data has been previously synced

**Access:**
1. Attempt to access FIRELINE 360
2. If server unreachable, click "Open your offline field copy"
3. Field mode loads with cached data

### Required Roles

**Field Operator Permissions:**
- `engine.read` - View monitoring and forecasts
- `incidents.read_assigned` - View assigned incidents
- `incidents.create` - Create incidents
- `incidents.respond` - Update operational status
- `incidents.note` - Add notes and field observations
- `resources.assign` - Record resource assignments

---

## Incident Verification Workflow

### Verification Lifecycle

**UNREVIEWED**
  ↓
**UNDER REVIEW**
  ↓
**FIELD VERIFIED** or **NOT VERIFIED**

### Step 1: Review Detection

**Navigation:** Incidents → Select Incident

**Review Items:**
- Satellite detection location
- Detection confidence level
- Detection timestamp
- Weather conditions
- ML prediction (if available)

**Action:** Click "Start Review" to move to UNDER REVIEW

### Step 2: Field Investigation

**Navigate to Location:**
- Use GPS coordinates from detection
- Use operational map for reference
- Note terrain and accessibility

**Field Evidence Collection:**
- Take photos (if safe to do so)
- Record observations
- Note smoke, flames, heat signatures
- Document weather conditions
- Note time of observation

### Step 3: Record Verification

**Navigation:** Incident Workspace → Verification Tab

**Verification Options:**

**FIELD VERIFIED:**
- Confirmed wildfire observed
- Add evidence (photos, notes)
- Record observation time
- Add verifier name
- Add verification basis

**NOT VERIFIED:**
- No wildfire found at location
- Document reason (e.g., controlled burn, false positive)
- Add evidence if available
- Record observation time

### Step 4: Submit Verification

**Action:** Click "Submit Verification"

**Result:**
- Verification status updated
- Audit trail updated
- Evidence attached to incident
- Data queued for sync when connection available

---

## Field Evidence Collection

### Evidence Types

**Photo Evidence:**
- Take photos using field device
- Upload to incident
- Add description and timestamp
- Geotag if available

**Field Observations:**
- Text notes
- Weather observations
- Fire behavior observations
- Accessibility notes

**Document Evidence:**
- Upload PDF reports
- Maps
- Other relevant documents

### Evidence Guidelines

**Best Practices:**
- Include timestamp for all evidence
- Note location (GPS if available)
- Describe conditions clearly
- Prioritize safety over documentation
- Use consistent terminology

**Evidence Quality:**
- Clear photos with context
- Accurate timestamps
- Precise locations
- Objective descriptions
- Relevant to incident

---

## Offline Operations

### Data Sync

**Automatic Sync:**
- When connection restored, data syncs automatically
- Conflicts are flagged for review
- Sync status displayed in header

**Manual Sync:**
- Click "Sync Now" in field mode header
- Review sync status
- Resolve conflicts if flagged

### Offline Limitations

**Not Available Offline:**
- Live satellite data
- Live weather data
- ML predictions (cached only)
- Real-time incident updates
- NEW incident creation (reads cached only)

**Available Offline:**
- Previously synced incidents
- Cached satellite detections
- Cached weather data
- Field evidence (local)
- Incident notes (local)

### Data Freshness

**Check Sync Status:**
- Last sync time displayed in header
- Data age warnings for stale information
- "Server unreachable" banner when offline

**Recommendation:**
- Sync before entering field
- Sync after returning from field
- Note data age when making decisions

---

## Resource Assignment

### Recording Assignments

**Navigation:** Incident Workspace → Resources Tab

**Assignment Fields:**
- Resource type (vehicle, personnel, equipment)
- Resource identifier
- Assignment time
- Assigned to (person/team)
- Assignment status

### Assignment Workflow

**1. Select Resource:**
- Choose from resource directory
- Or create new resource entry

**2. Assign to Incident:**
- Select incident
- Set assignment time
- Add notes if needed

**3. Update Status:**
- Mark as deployed, on-scene, released
- Update status as situation changes

**4. Sync When Connected:**
- Assignments sync automatically
- Review sync status

---

## Operational Status Updates

### Status Options

**Draft:** Initial incident creation
**Reported:** Incident reported but not investigated
**Under Investigation:** Active field investigation
**Active Response:** Firefighting operations in progress
**Monitoring:** Fire contained, being monitored
**Contained:** Fire contained
**Resolved:** Incident resolved
**Archived:** Historical record

### Updating Status

**Navigation:** Incident Workspace → Status Tab

**Procedure:**
1. Select new status
2. Add note explaining change
3. Add timestamp
4. Submit update

**Audit Trail:**
- All status changes logged
- Actor recorded
- Timestamp recorded
- Reason documented

---

## Safety Considerations

### Priorities

**1. Personal Safety:**
- Never compromise safety for documentation
- Evacuate if conditions become dangerous
- Follow established safety protocols

**2. Data Safety:**
- Sync data when connection available
- Backup evidence photos
- Note device battery life

**3. Operational Safety:**
- Use FIRELINE 360 as decision support
- Verify information from multiple sources
- Communicate with command center

### Limitations

**DO NOT:**
- Rely solely on satellite detections
- Assume ML predictions are accurate
- Ignore local knowledge
- Compromise safety for data collection

**DO:**
- Cross-reference with other sources
- Verify with ground observations
- Use local expertise
- Prioritize safety

---

## Troubleshooting

### Sync Issues

**Problem:** Data won't sync

**Solutions:**
- Check internet connection
- Verify server is accessible
- Check sync status for conflicts
- Retry sync manually

**Problem:** Conflict detected

**Solutions:**
- Review conflicting changes
- Choose which version to keep
- Contact command center if unsure

### Offline Issues

**Problem:** Field mode won't load

**Solutions:**
- Verify previous sync completed
- Check browser storage permissions
- Clear browser cache and retry
- Contact technical support

### Data Issues

**Problem:** Stale data displayed

**Solutions:**
- Check last sync time
- Sync when connection available
- Note data age in decisions
- Contact command center for updates

---

## Best Practices

### Before Field Deployment

1. **Sync Data:**
   - Ensure latest data synced
   - Verify sync completed successfully
   - Note last sync time

2. **Prepare Device:**
   - Charge device fully
   - Test field mode functionality
   - Verify camera access

3. **Review Assignments:**
   - Check assigned incidents
   - Review incident details
   - Note priority incidents

### During Field Operations

1. **Document Thoroughly:**
   - Record observations accurately
   - Take photos with context
   - Note timestamps consistently

2. **Update Status:**
   - Update incident status promptly
   - Communicate changes to command
   - Note reasons for changes

3. **Prioritize Safety:**
   - Never compromise safety
   - Evacuate if dangerous
   - Follow established protocols

### After Field Operations

1. **Sync Data:**
   - Sync when connection available
   - Review sync status
   - Resolve any conflicts

2. **Review Documentation:**
   - Verify evidence attached
   - Check notes are complete
   - Confirm status updates

3. **Debrief:**
   - Report findings to command
   - Note any system issues
   - Suggest improvements

---

## Communication

### With Command Center

**Report Findings:**
- Use incident notes for documentation
- Sync data regularly
- Communicate urgent issues via radio/phone

**Request Support:**
- Use incident workspace to request resources
- Note urgency in requests
- Sync requests when connected

### With Other Field Operators

**Share Information:**
- Use incident notes for shared context
- Sync data when in coverage areas
- Coordinate verification efforts

---

## Appendix

### Role Permissions Reference

| Permission | Description |
|------------|-------------|
| engine.read | View monitoring and forecasts |
| incidents.read_assigned | View assigned incidents |
| incidents.create | Create incidents |
| incidents.respond | Update operational status |
| incidents.note | Add notes and field observations |
| resources.assign | Record resource assignments |

### Quick Reference

**Verification:** UNREVIEWED → UNDER REVIEW → VERIFIED/NOT VERIFIED
**Sync:** Automatic when connected, manual option available
**Evidence:** Photos, notes, documents with timestamps
**Safety:** Always prioritize safety over documentation

### Contact Information

**Technical Support:** [Provide contact details]
**Command Center:** [Provide contact details]
**Emergency:** [Provide emergency contact details]
