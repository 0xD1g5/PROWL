# Field coverage

Which collector supplies each field PROWL displays or exports. `airodump` means only airodump supplies it. `kismet` means only Kismet supplies it. `both` means both collectors supply it, and the note names any vocabulary difference. `derived` means PROWL computes it for either collector, including PROWL metadata.

## API response fields

| Field | Source | Note |
| --- | --- | --- |
| `ApObservation.band` | both | Airodump frequency band or Kismet frequency in kHz mapped to a band. |
| `ApObservation.best_power` | both | Strongest signal in dBm from either collector; Kismet zero is NULL. |
| `ApObservation.channel` | both | Airodump channel column or Kismet base channel; -1 or blank is NULL. |
| `ApObservation.collector_kind` | derived | PROWL derives the family from the recorded capture file names. |
| `ApObservation.crosscheck_reason` | derived | PROWL records why a native position was not tested against the track. |
| `ApObservation.err_m` | both | Error radius: interpolation radius on airodump; derived from the track cross-check on Kismet native positions. |
| `ApObservation.essid` | both | Airodump ESSID column or Kismet SSID; shown through the capture-text escape. |
| `ApObservation.est_lat` | both | Airodump places it from the GPS track; Kismet uses its own peak fix. |
| `ApObservation.est_lon` | both | Airodump places it from the GPS track; Kismet uses its own peak fix. |
| `ApObservation.est_method` | both | Airodump writes strongest_sighting or strongest_interp from the track; Kismet writes native_peak. |
| `ApObservation.first_seen_utc` | both | First sighting time from either collector. |
| `ApObservation.hidden` | both | Set from an empty or cloaked SSID on either collector. |
| `ApObservation.is_self` | derived | PROWL flags the operator's own AP by BSSID, not a capture field. |
| `ApObservation.kismet_type` | kismet | Original Kismet device type for the AP; null on airodump rows. |
| `ApObservation.last_seen_utc` | both | Last sighting time from either collector. |
| `ApObservation.probes_redacted` | derived | PROWL redacts probe tallies by default; the flag is not a capture field. |
| `ApObservation.radius_source_m` | derived | PROWL records the cross-check figure the native error radius was taken from. |
| `ApObservation.security_class` | derived | PROWL normalises the privacy token or Kismet crypt string to one class. |
| `ApObservation.session_id` | derived | Internal session id assigned by PROWL. |
| `ApObservation.session_key` | both | Session key built by the engine from the capture folder or file name. |
| `ApObservation.session_name` | derived | PROWL metadata, not a capture field |
| `BeaconCounts.implausible` | airodump | Parsed from the airodump .cap file; Kismet has no .cap. |
| `BeaconCounts.multi_sample` | airodump | Parsed from the airodump .cap file; Kismet has no .cap. |
| `BeaconCounts.no_beacon` | airodump | Parsed from the airodump .cap file; Kismet has no .cap. |
| `BeaconCounts.parsed` | airodump | Parsed from the airodump .cap file; Kismet has no .cap. |
| `BeaconCounts.plausible` | airodump | Parsed from the airodump .cap file; Kismet has no .cap. |
| `CardAlertItem.alert_class` | kismet | Kismet alert class, escaped where shown. |
| `CardAlertItem.header` | kismet | Kismet alert header, escaped where shown. |
| `CardAlertItem.t` | kismet | Kismet alert time as a UTC epoch. |
| `CardKismetAlerts.non_system` | kismet | Kismet alerts whose class is not SYSTEM. |
| `CardKismetAlerts.reason` | kismet | Why the alert count is not captured or unknown. |
| `CardKismetAlerts.state` | kismet | Whether Kismet's alert count is a value, not captured or unknown. |
| `CardKismetAlerts.system` | kismet | Kismet alerts of class SYSTEM. |
| `CardKismetBlock.aps_located` | kismet | Kismet access points with a device position. |
| `CardKismetBlock.aps_total` | kismet | Kismet access point devices ingested. |
| `CardKismetBlock.logged_packets` | kismet | Kismet packets that were logged with a device. |
| `CardKismetBlock.remainder_total` | kismet | Kismet devices not ingested. |
| `CardKismetRemainderRow.devices` | kismet | Kismet devices of this type not ingested for this reason. |
| `CardKismetRemainderRow.kismet_type` | kismet | Original Kismet device type label, escaped. |
| `CardKismetRemainderRow.label` | kismet | Kismet device type label, escaped and shortened. |
| `CardKismetRemainderRow.reason` | kismet | Why PROWL does not ingest this Kismet type. |
| `CardPositionCheck.reason` | kismet | Why the track cross-check is not applicable or unknown. Kismet-only availability: PROWL computes it from Kismet's fix and the GPS track, and an airodump session reads n/a. |
| `CardPositionCheck.state` | kismet | Whether the track cross-check is a value, not applicable or unknown. Kismet-only availability: PROWL computes it from Kismet's fix and the GPS track, and an airodump session reads n/a. |
| `CardPositionCheck.verdict` | derived | Agrees, partly, disagrees or too few, derived at read time from the AP residual p95. |
| `CardPositionCheckAp.no_fix` | derived | APs Kismet gave no fix for. |
| `CardPositionCheckAp.no_fix_time` | derived | APs with a fix but no usable fix time. |
| `CardPositionCheckAp.no_route` | derived | APs not testable because no route was ingested. |
| `CardPositionCheckAp.no_track_near` | derived | APs with no track point near the fix time. |
| `CardPositionCheckAp.offset_n` | derived | APs with a usable clock offset. |
| `CardPositionCheckAp.offset_no_speed` | derived | Tested APs left out of the clock offset because the track logged no speed. |
| `CardPositionCheckAp.offset_p50_s` | derived | Median clock offset in seconds. |
| `CardPositionCheckAp.offset_p5_s` | derived | 5th percentile clock offset in seconds. |
| `CardPositionCheckAp.offset_p95_s` | derived | 95th percentile clock offset in seconds. |
| `CardPositionCheckAp.offset_too_large` | derived | Whether the offset reached the search window and is not presented. |
| `CardPositionCheckAp.outside_track_window` | derived | APs whose fix time falls outside the track window. |
| `CardPositionCheckAp.population` | derived | APs counted by the cross-check, placeholders excluded. |
| `CardPositionCheckAp.residual_max_m` | derived | Largest distance in metres from Kismet's fix to the track. |
| `CardPositionCheckAp.residual_p50_m` | derived | Median distance in metres from Kismet's fix to the track. |
| `CardPositionCheckAp.residual_p95_m` | derived | 95th percentile distance in metres from Kismet's fix to the track. |
| `CardPositionCheckAp.tested` | derived | APs whose Kismet fix was tested against the track. |
| `CardPositionCheckAp.timejoin_p50_m` | derived | Median distance in metres when Kismet's fix is joined to the track by time alone. |
| `CardPositionCheckClients.no_fix` | derived | Clients Kismet gave no fix for. |
| `CardPositionCheckClients.offset_n` | derived | Clients with a usable clock offset. |
| `CardPositionCheckClients.offset_p50_s` | derived | Median client clock offset in seconds. |
| `CardPositionCheckClients.residual_max_m` | derived | Largest client distance in metres. |
| `CardPositionCheckClients.residual_p50_m` | derived | Median client distance in metres from Kismet's fix to the track. |
| `CardPositionCheckClients.residual_p95_m` | derived | 95th percentile client distance in metres. |
| `CardPositionCheckClients.tested` | derived | Clients whose Kismet fix was tested against the track. |
| `CardPositionCheckClients.untested_other` | derived | Clients not tested for another reason. |
| `CardPositionCheckConstants.agrees_p95_m` | derived | AP residual p95 at or below which the verdict is agrees. |
| `CardPositionCheckConstants.floor_m` | derived | Smallest native radius in metres. |
| `CardPositionCheckConstants.min_tested` | derived | Fewest tested APs for a verdict other than too few. |
| `CardPositionCheckConstants.outlier_m` | derived | Distance in metres above which a tested fix is an outlier. |
| `CardPositionCheckConstants.partly_p95_m` | derived | AP residual p95 at or below which the verdict is partly. |
| `CardPositionCheckConstants.speed_floor_ms` | derived | Slowest track speed in metres per second used for the offset. |
| `CardPositionCheckConstants.window_s` | derived | Seconds either side of the fix time searched on the track. |
| `ClientObservation.best_power` | both | Strongest signal in dBm from either collector. |
| `ClientObservation.first_seen_utc` | both | First sighting time from either collector. |
| `ClientObservation.last_seen_utc` | both | Last sighting time from either collector. |
| `ClientObservation.mac` | both | Client address from either collector. |
| `ClientObservation.packets` | airodump | Packet count from the airodump CSV; Kismet clients record none. |
| `ClientObservation.randomized` | derived | Computed from the locally administered bit of the client address. |
| `ClientObservation.vendor` | derived | Offline OUI lookup by PROWL; never run on a randomized address. |
| `CompareChangedCount.downgrades` | derived | PROWL counts security downgrades. |
| `CompareComparability.detail` | derived | PROWL comparability wording. |
| `CompareComparability.fields` | derived | PROWL names the collector-only fields the compared drives disagree on. |
| `CompareComparability.kind` | derived | PROWL comparability finding kind. |
| `CompareComparability.session_keys` | derived | PROWL lists the drives involved. |
| `CompareCount.count` | derived | PROWL counts networks. |
| `CompareCount.of` | derived | PROWL denominator of the figure. |
| `CompareCount.of_label` | derived | PROWL wording for the denominator. |
| `CompareCoverage.by_session` | derived | PROWL coverage verdict per drive. |
| `CompareCoverage.radius_m` | derived | PROWL metadata, not a capture field |
| `CompareCoverage.reason` | derived | PROWL coverage verdict reason. |
| `CompareExplained.by_category` | derived | PROWL counts explained security differences per reviewed category. |
| `CompareExplained.count` | derived | PROWL counts security differences the collector explains. |
| `CompareExplained.of` | derived | PROWL denominator of the figure. |
| `CompareExplained.of_label` | derived | PROWL wording for the denominator. |
| `CompareHeadline.self_excluded` | derived | PROWL counts the operator's own APs excluded from the figures. |
| `CompareNotComparable.field` | derived | PROWL names the collector-specific field that could not be compared, or the security entry. |
| `CompareNotComparable.from_class` | derived | PROWL copies the baseline side's security class onto the security entry; null on every other entry. |
| `CompareNotComparable.reason` | derived | PROWL records the collector that cannot capture the field, why it is unknown, or the reviewed category code. |
| `CompareNotComparable.session_key` | both | Session key built by the engine from the capture folder or file name. |
| `CompareNotComparable.to_class` | derived | PROWL copies the comparison side's security class onto the security entry; null on every other entry. |
| `CompareObservation.collector_kind` | derived | PROWL derives the family from the recorded capture file names. |
| `CompareObservation.crosscheck_reason` | derived | PROWL records why a native position was not tested against the track. |
| `CompareObservation.err_m` | both | Error radius: interpolation radius on airodump; derived from the track cross-check on Kismet native positions. |
| `CompareObservation.est_lat` | both | Airodump places it from the GPS track; Kismet uses its own peak fix. |
| `CompareObservation.est_lon` | both | Airodump places it from the GPS track; Kismet uses its own peak fix. |
| `CompareObservation.est_method` | both | Airodump writes strongest_sighting or strongest_interp from the track; Kismet writes native_peak. |
| `CompareObservation.radius_source_m` | derived | PROWL records the cross-check figure the native error radius was taken from. |
| `CompareObservation.session_key` | both | Session key built by the engine from the capture folder or file name. |
| `ComparePage.coverage_radius_m` | derived | PROWL metadata, not a capture field |
| `ComparePage.limit` | derived | PROWL metadata, not a capture field |
| `ComparePage.offset` | derived | PROWL metadata, not a capture field |
| `ComparePage.radius_is_default` | derived | PROWL metadata, not a capture field |
| `ComparePage.total` | derived | PROWL metadata, not a capture field |
| `CompareRandomized.by_session` | derived | PROWL counts randomized addresses per drive. |
| `CompareRandomized.count` | derived | PROWL counts randomized addresses. |
| `CompareRandomized.of` | derived | PROWL denominator of the figure. |
| `CompareRandomized.of_label` | derived | PROWL wording for the denominator. |
| `CompareRow.band` | both | Airodump frequency band or Kismet frequency mapped to a band. |
| `CompareRow.best_power` | both | Strongest signal in dBm from either collector. |
| `CompareRow.bssid` | both | Device address from airodump CSV or the Kismet device key. |
| `CompareRow.channel` | both | Airodump channel column or Kismet base channel. |
| `CompareRow.essid` | both | Airodump ESSID column or Kismet SSID. |
| `CompareRow.gone_evidence` | derived | PROWL evidence that a network is gone. |
| `CompareRow.hidden` | both | Set from an empty or cloaked SSID on either collector. |
| `CompareRow.is_self` | derived | PROWL flags the operator's own AP by BSSID. |
| `CompareRow.new_evidence` | derived | PROWL evidence that a network is new. |
| `CompareRow.randomized` | derived | Computed from the locally administered bit of the address. |
| `CompareRow.security_class` | derived | PROWL normalises the privacy token or Kismet crypt string to one class. |
| `CompareRow.security_direction` | derived | PROWL direction of a security change. |
| `CompareRow.security_from` | derived | PROWL normalised class on the earlier drive. |
| `CompareRow.security_to` | derived | PROWL normalised class on the later drive. |
| `CompareRow.seen_count` | derived | PROWL counts the drives that saw the network. |
| `CompareRow.seen_in` | derived | PROWL lists the drives that saw the network. |
| `CompareRow.status` | derived | PROWL comparison status of the network across drives. |
| `CompareRow.varies` | derived | PROWL flags fields that differ between drives. |
| `CompareRow.vendor` | derived | Offline OUI lookup by PROWL; never run on a randomized address. |
| `CompareSession.collector_kind` | derived | PROWL derives the family from the recorded capture file names. |
| `CompareSession.label` | derived | PROWL metadata, not a capture field |
| `CompareSession.role` | derived | PROWL metadata, not a capture field |
| `CompareSession.session_key` | both | Session key built by the engine from the capture folder or file name. |
| `CompareSession.start_utc` | both | Session start from the airodump .meta or the Kismet capture times. |
| `CompareTestedAt.err_m` | both | Error radius: interpolation radius on airodump; derived from the track cross-check on Kismet native positions. |
| `CompareTestedAt.est_method` | both | Airodump writes strongest_sighting or strongest_interp from the track; Kismet writes native_peak. |
| `CompareTestedAt.session_key` | both | Session key built by the engine from the capture folder or file name. |
| `CompareUnion.count` | derived | PROWL counts networks in the union. |
| `CompareUnion.of_label` | derived | PROWL wording for the denominator. |
| `DbTotalsBlock.locally_admin_aps` | derived | Computed from the BSSID locally administered bit. |
| `DbTotalsBlock.native` | kismet | Kismet logged packets with a native position, database-wide; present only when there are any. |
| `DbTotalsBlock.pct_native` | derived | PROWL computes the share; present only with native. |
| `DbTotalsBlock.top_vendors` | derived | Offline OUI lookup by PROWL. |
| `DbTotalsBlock.vendor_locally_admin` | derived | Offline OUI lookup by PROWL. |
| `DbTotalsBlock.vendor_resolved` | derived | Offline OUI lookup by PROWL. |
| `DbTotalsBlock.vendor_total` | derived | Offline OUI lookup by PROWL. |
| `DbTotalsBlock.vendor_unresolved` | derived | Offline OUI lookup by PROWL. |
| `DeletedSession.display_name` | derived | PROWL metadata, not a capture field |
| `DeletedSession.session_id` | derived | PROWL metadata, not a capture field |
| `DeletedSession.session_key` | both | Session key built by the engine from the capture folder or file name. |
| `DeletedSessionRef.deleted_utc` | derived | PROWL metadata, not a capture field |
| `DeletedSessionRef.label` | derived | PROWL metadata, not a capture field |
| `DeletedSessionRef.session_key` | both | Session key built by the engine from the capture folder or file name. |
| `ErrBasisState.reason` | derived | PROWL records why the basis is not applicable or unknown. |
| `ErrBasisState.state` | derived | PROWL records whether the error-radius basis is a value, not applicable, or unknown. |
| `ErrBasisState.value` | derived | PROWL names the basis of the error radius. |
| `GeoAttribution.cause` | derived | PROWL geo verdict from the boundary file. |
| `GeoAttribution.code` | derived | PROWL geo verdict from the boundary file. |
| `GeoAttribution.includes_outside` | derived | PROWL geo verdict from the boundary file. |
| `GeoAttribution.kind` | derived | PROWL geo verdict from the boundary file. |
| `GeoAttribution.name` | derived | PROWL geo verdict from the boundary file. |
| `GeoAttribution.position_err_m` | derived | Position error carried into the geo verdict. |
| `GeoAttribution.radius_m` | derived | Position error radius carried into the geo verdict. |
| `GeoAttribution.tolerance_m` | derived | PROWL boundary tolerance, not a capture field. |
| `GeoCandidate.code` | derived | PROWL geo verdict from the boundary file. |
| `GeoCandidate.name` | derived | PROWL geo verdict from the boundary file. |
| `ImpactCounts.kept` | derived | PROWL metadata, not a capture field |
| `ImpactCounts.removed` | derived | PROWL metadata, not a capture field |
| `ImpactCounts.total` | derived | PROWL metadata, not a capture field |
| `ImpactReport.id` | derived | PROWL metadata, not a capture field |
| `ImpactReport.name` | derived | PROWL metadata, not a capture field |
| `ImpactReport.via_saved_query` | derived | PROWL metadata, not a capture field |
| `ImpactSavedQuery.id` | derived | PROWL metadata, not a capture field |
| `ImpactSavedQuery.name` | derived | PROWL metadata, not a capture field |
| `IngestReport.session_key` | both | Session key built by the engine from the capture folder or file name. |
| `IngestReport.tier` | derived | PROWL metadata, not a capture field |
| `IngestReport.warnings` | derived | PROWL data-quality warnings, not a capture field. |
| `IntegritySummary.by_integrity` | derived | PROWL tallies its own hash verification states. |
| `IntegritySummary.files` | derived | PROWL counts recorded source files. |
| `IntegritySummary.verifiable` | derived | PROWL counts files a manifest can cover. |
| `IntegritySummary.verified` | derived | PROWL verifies source file hashes against the manifest. |
| `InterpolationBlock.ap_estimates` | both | Access points with an estimated position. |
| `InterpolationBlock.ap_estimates_interp` | airodump | Estimates placed by interpolation. |
| `InterpolationBlock.ap_estimates_track` | airodump | Estimates placed from the track tier. |
| `InterpolationBlock.err_avg_m` | airodump | Interpolation error radius; native Kismet positions carry none. |
| `InterpolationBlock.err_max_m` | airodump | Interpolation error radius; native Kismet positions carry none. |
| `InterpolationBlock.err_min_m` | airodump | Interpolation error radius; native Kismet positions carry none. |
| `InterpolationBlock.gaps` | airodump | Airodump track pass only; Kismet runs no interpolation. |
| `InterpolationBlock.gaps_used` | airodump | Airodump track pass only; Kismet runs no interpolation. |
| `InterpolationBlock.interp` | airodump | Sightings positioned by interpolation. |
| `InterpolationBlock.interpolated` | airodump | Airodump track pass only; Kismet runs no interpolation. |
| `InterpolationBlock.none` | airodump | Sightings with no position from the track pass. |
| `InterpolationBlock.pct_interp` | derived | PROWL computes the share. |
| `InterpolationBlock.pct_none` | derived | PROWL computes the share. |
| `InterpolationBlock.pct_track` | derived | PROWL computes the share. |
| `InterpolationBlock.sightings` | both | Airodump sightings; Kismet logged packets. |
| `InterpolationBlock.skipped_len` | airodump | Airodump track pass only; Kismet runs no interpolation. |
| `InterpolationBlock.skipped_speed` | airodump | Airodump track pass only; Kismet runs no interpolation. |
| `InterpolationBlock.skipped_twisty` | airodump | Airodump track pass only; Kismet runs no interpolation. |
| `InterpolationBlock.track` | airodump | Sightings positioned from the track tier. |
| `InterpolationBlock.upgraded` | airodump | Airodump track pass only; Kismet runs no interpolation. |
| `KismetBlock.aps` | kismet | Access points ingested from Kismet. |
| `KismetBlock.beacons` | kismet | Fixed marker: beacon parsing does not apply to Kismet. |
| `KismetBlock.clients` | kismet | Clients ingested from Kismet. |
| `KismetBlock.db_version` | kismet | Kismet database schema version. |
| `KismetBlock.devices` | kismet | Devices in the Kismet database. |
| `KismetBlock.interpolation` | kismet | Fixed marker: the interpolation pass does not run on Kismet. |
| `KismetBlock.kismet_version` | kismet | Version string stored in the Kismet database. |
| `KismetBlock.located_aps` | kismet | Access points with a strongest-signal fix. |
| `KismetBlock.located_clients` | kismet | Clients with a strongest-signal fix. |
| `KismetBlock.macs_no_device` | kismet | Addresses with packets but no device. |
| `KismetBlock.not_ingested` | kismet | Devices whose type PROWL does not ingest. |
| `KismetBlock.not_located` | kismet | Devices with no strongest-signal fix. |
| `KismetBlock.packets` | kismet | Packets in the Kismet database. |
| `KismetBlock.packets_no_device` | kismet | Packets with no matching device. |
| `KismetBlock.packets_no_position` | kismet | Packets carrying no position. |
| `KismetBlock.packets_not_ingested` | kismet | Packets of devices PROWL does not ingest. |
| `KismetBlock.packets_zero_mac` | kismet | Packets carrying an all-zero address. |
| `KismetBlock.sightings` | kismet | Kismet logged packets stored as sightings. |
| `KismetBlock.sightings_ap` | kismet | Logged packets that belong to access points. |
| `KismetBlock.sightings_client` | kismet | Logged packets that belong to clients. |
| `KismetBlock.sightings_unlocated_devices` | kismet | Logged packets that belong to not-located devices. |
| `KismetTypeRow.destination` | kismet | Where the type table sends the device. |
| `KismetTypeRow.devices` | kismet | Devices of this type in the Kismet database. |
| `KismetTypeRow.kismet_type` | kismet | Original Kismet device type label. |
| `KismetTypeRow.located` | kismet | Devices of this type with a strongest-signal fix. |
| `KismetTypeRow.packets` | kismet | Logged packets for devices of this type. |
| `KismetTypeRow.reason` | kismet | Fixed reason string from the Kismet type table. |
| `KismetTypeRow.warn` | derived | PROWL decides whether the disposition warrants a warning. |
| `MobileState.reason` | derived | PROWL records why Mobile is not captured or unknown. |
| `MobileState.state` | derived | PROWL records whether Mobile is a value, not captured, or unknown. |
| `MobileState.value` | kismet | Mobile flag from Kismet's location box. |
| `NetworkDetail.bssid` | both | Device address from airodump CSV or the Kismet device key. |
| `NetworkDetail.first_seen_utc` | both | Earliest sighting across sessions from either collector. |
| `NetworkDetail.last_seen_utc` | both | Latest sighting across sessions from either collector. |
| `NetworkDetail.locally_admin` | derived | Computed from the BSSID locally administered bit. |
| `NetworkDetail.placeholder` | derived | PROWL marks the all-zero pseudo-AP; not a capture field. |
| `NetworkDetail.vendor` | derived | Offline OUI lookup by PROWL; never run on a randomized address. |
| `NetworkPage.limit` | derived | PROWL metadata, not a capture field |
| `NetworkPage.offset` | derived | PROWL metadata, not a capture field |
| `NetworkPage.pqc_safe_allowlist_size` | derived | Size of PROWL's own post-quantum allowlist. |
| `NetworkPage.total` | derived | PROWL metadata, not a capture field |
| `NetworkRow.band` | both | Airodump frequency band or Kismet frequency in kHz mapped to a band. |
| `NetworkRow.best_power` | both | Strongest signal in dBm from either collector; Kismet zero is NULL. |
| `NetworkRow.bssid` | both | Device address from airodump CSV or the Kismet device key. |
| `NetworkRow.channel` | both | Airodump channel column or Kismet base channel; -1 or blank is NULL. |
| `NetworkRow.collector_kind` | derived | PROWL derives the family from the recorded capture file names. |
| `NetworkRow.crosscheck_reason` | derived | PROWL records why a native position was not tested against the track. |
| `NetworkRow.err_m` | both | Error radius: interpolation radius on airodump; derived from the track cross-check on Kismet native positions. |
| `NetworkRow.essid` | both | Airodump ESSID column or Kismet SSID; shown through the capture-text escape. |
| `NetworkRow.est_lat` | both | Airodump places it from the GPS track; Kismet uses its own peak fix. |
| `NetworkRow.est_lon` | both | Airodump places it from the GPS track; Kismet uses its own peak fix. |
| `NetworkRow.est_method` | both | Airodump writes strongest_sighting or strongest_interp from the track; Kismet writes native_peak. |
| `NetworkRow.first_seen_utc` | both | First sighting time from either collector. |
| `NetworkRow.hidden` | both | Set from an empty or cloaked SSID on either collector. |
| `NetworkRow.is_self` | derived | PROWL flags the operator's own AP by BSSID, not a capture field. |
| `NetworkRow.kismet_type` | kismet | Original Kismet device type for the AP; null on airodump rows. |
| `NetworkRow.last_seen_utc` | both | Last sighting time from either collector. |
| `NetworkRow.locally_admin` | derived | Computed from the BSSID locally administered bit. |
| `NetworkRow.radius_source_m` | derived | PROWL records the cross-check figure the native error radius was taken from. |
| `NetworkRow.security_class` | derived | PROWL normalises the privacy token or Kismet crypt string to one class. |
| `NetworkRow.vendor` | derived | Offline OUI lookup by PROWL; never run on a randomized address. |
| `PlaceholderDetail.bssid` | both | Placeholder address found in the capture. |
| `PlaceholderDetail.placeholder` | derived | PROWL marks the all-zero pseudo-AP. |
| `PlaceholderSession.probes_redacted` | derived | PROWL redacts probe tallies by default. |
| `PlaceholderSession.session_id` | derived | Internal session id assigned by PROWL. |
| `PlaceholderSession.session_key` | both | Session key built by the engine from the capture folder or file name. |
| `PlaceholderSession.session_name` | derived | PROWL metadata, not a capture field |
| `PmfState.reason` | derived | PROWL records why PMF is not captured or unknown. |
| `PmfState.state` | derived | PROWL records whether PMF is a value, not captured, or unknown. |
| `PmfState.value` | both | PMF value from airodump's beacon RSN element or Kismet's MFP flags. |
| `PositioningBlock.has_track` | both | Whether a GPS track was ingested for the session. |
| `PositioningBlock.interp` | airodump | Sightings positioned by interpolation in the track pass. |
| `PositioningBlock.located` | derived | PROWL counts located sightings. |
| `PositioningBlock.native` | kismet | Sightings placed at Kismet's own GPS fix. |
| `PositioningBlock.none` | airodump | Sightings with no position from the track pass. |
| `PositioningBlock.pct_interp` | derived | PROWL computes the share. |
| `PositioningBlock.pct_native` | derived | PROWL computes the native share. |
| `PositioningBlock.pct_none` | derived | PROWL computes the share. |
| `PositioningBlock.pct_track` | derived | PROWL computes the share. |
| `PositioningBlock.percent_located` | derived | PROWL computes the located share. |
| `PositioningBlock.session_id` | derived | Internal session id assigned by PROWL. |
| `PositioningBlock.sightings` | both | Airodump sightings; Kismet logged packets. |
| `PositioningBlock.track` | airodump | Sightings positioned from the GPS track tier of the track pass. |
| `PqcAkm.kind` | derived | PROWL classifies the AKM kind. |
| `PqcAkm.name` | derived | PROWL names the selector from its own table. |
| `PqcAkm.selector` | airodump | Beacon IE AKM selector from the airodump .cap; Kismet has no beacon IE. |
| `PqcAkm.token` | airodump | Airodump CSV authentication token. |
| `PqcCaptured.state` | airodump | Parse state of the airodump .cap; Kismet has no .cap. |
| `PqcCipher.broken` | derived | PROWL decides whether the cipher is broken today. |
| `PqcCipher.name` | derived | PROWL names the selector from its own table. |
| `PqcCipher.selector` | airodump | Beacon IE cipher selector from the airodump .cap; Kismet has no beacon IE. |
| `PqcCipher.token` | airodump | Airodump CSV cipher token. |
| `PqcDetail.broken_paths` | derived | PROWL lists the broken paths found. |
| `PqcDetail.legacy_ciphers` | derived | PROWL lists legacy ciphers offered beside a stronger one. |
| `PqcDetail.open_path` | derived | PROWL flag for an open path. |
| `PqcDisagreement.csv_bucket` | derived | PROWL bucket decided from the CSV fields. |
| `PqcDisagreement.ie_bucket` | derived | PROWL bucket decided from the beacon IE. |
| `PqcFrames.bssids` | airodump | Distinct BSSIDs involved, counted from the airodump .cap. |
| `PqcFrames.frames` | airodump | Frames counted from the airodump .cap. |
| `PqcPosture.aps` | derived | PROWL counts access points in the session. |
| `PqcPosture.beacons` | airodump | Parse state of the airodump beacon IE; Kismet has no beacon IE. |
| `PqcPosture.card_order` | derived | PROWL posture card order. |
| `PqcPosture.collector_kind` | derived | PROWL derives the family from the recorded capture file names. |
| `PqcPosture.local_start` | derived | PROWL formats the start with the session display offset. |
| `PqcPosture.name` | derived | PROWL metadata, not a capture field |
| `PqcPosture.pqc_safe_allowlist_size` | derived | Size of PROWL's own post-quantum allowlist. |
| `PqcPosture.rounding` | derived | PROWL rounding rule, not a capture field. |
| `PqcPosture.self_aps` | derived | PROWL flags the operator's own AP by BSSID. |
| `PqcPosture.session_id` | derived | Internal session id assigned by PROWL. |
| `PqcPosture.truncated` | airodump | Whether any airodump .cap was parsed only partially. |
| `PqcPosture.unread_caps` | airodump | Whether any airodump .cap was not read at all. |
| `PqcPosture.wpa_without_cipher_is_broken` | derived | PROWL rule constant, not a capture field. |
| `PqcPostureBroken.pct_of_all` | derived | PROWL computes the share. |
| `PqcPostureBroken.total` | derived | PROWL counts broken access points. |
| `PqcPostureBucketCount.bucket` | derived | PROWL post-quantum bucket. |
| `PqcPostureBucketCount.count` | derived | PROWL counts access points per bucket. |
| `PqcPostureBucketRow.bucket` | derived | PROWL post-quantum bucket. |
| `PqcPostureBucketRow.count` | derived | PROWL counts access points per bucket. |
| `PqcPostureBucketRow.pct` | derived | PROWL computes the share. |
| `PqcPostureCountPct.count` | derived | PROWL counts access points. |
| `PqcPostureCountPct.pct` | derived | PROWL computes the share. |
| `PqcPostureDowngrade.sae` | derived | PROWL counts access points that advertise SAE. |
| `PqcPostureDowngrade.sae_pct_of_all` | derived | PROWL computes the share. |
| `PqcPostureOtherVendors.count` | derived | PROWL counts access points of the remaining vendors. |
| `PqcPostureOtherVendors.manufacturers` | derived | PROWL counts the remaining vendors. |
| `PqcPostureOtherVendors.pct` | derived | PROWL computes the share. |
| `PqcPosturePmf.rsn` | both | Access points with an RSN element, from the airodump .cap or Kismet's crypt bitfield. |
| `PqcPosturePmf.rsn_pct_of_all` | derived | PROWL computes the share. |
| `PqcPosturePmf.source` | derived | PROWL records which collector record the PMF figures come from. |
| `PqcPosturePmf.state` | both | Parse state of the airodump beacon IE, or of Kismet's advertised SSID record. |
| `PqcPostureRow.count` | derived | PROWL counts access points per row. |
| `PqcPostureRow.key` | derived | PROWL posture row key. |
| `PqcPostureRow.pct` | derived | PROWL computes the share. |
| `PqcPostureStateRow.code` | derived | PROWL geo verdict from the boundary file. |
| `PqcPostureStateRow.count` | derived | PROWL counts access points per state. |
| `PqcPostureStateRow.key` | derived | PROWL posture row key. |
| `PqcPostureStateRow.name` | derived | PROWL geo verdict from the boundary file. |
| `PqcPostureStateRow.pct` | derived | PROWL computes the share. |
| `PqcPostureSubsetRow.count` | derived | PROWL counts access points per row. |
| `PqcPostureSubsetRow.key` | derived | PROWL posture row key. |
| `PqcPostureSubsetRow.pct_of_all` | derived | PROWL computes the share. |
| `PqcPostureSubsetRow.pct_of_subset` | derived | PROWL computes the share. |
| `PqcPostureVendorRow.count` | derived | PROWL counts access points per vendor. |
| `PqcPostureVendorRow.manufacturer` | derived | Offline OUI lookup by PROWL. |
| `PqcPostureVendorRow.pct` | derived | PROWL computes the share. |
| `PqcPostureVendors.pct_of_all` | derived | PROWL computes the share. |
| `PqcPostureVendors.total` | derived | PROWL counts vulnerable access points. |
| `PqcVerdict.akm_selectors` | airodump | AKM selectors from the airodump beacon IE. |
| `PqcVerdict.auth_raw` | airodump | Airodump CSV authentication column; NULL for Kismet. |
| `PqcVerdict.bits` | derived | PROWL security-bits estimate. |
| `PqcVerdict.bits_exact` | derived | PROWL flag for whether the bits figure is exact. |
| `PqcVerdict.bucket` | derived | PROWL post-quantum bucket. |
| `PqcVerdict.cause` | derived | PROWL records the cause behind the bucket. |
| `PqcVerdict.cipher_raw` | airodump | Airodump CSV cipher column; NULL for Kismet. |
| `PqcVerdict.ie_kind` | airodump | Kind of beacon IE parsed from the airodump .cap. |
| `PqcVerdict.nist` | derived | PROWL NIST category. |
| `PqcVerdict.pairwise_selectors` | airodump | Pairwise cipher selectors from the airodump beacon IE. |
| `PqcVerdict.privacy_raw` | both | Different vocabularies: airodump CSV privacy token versus Kismet whole crypt string. |
| `PqcVerdict.rsn_raw_hex` | airodump | Raw RSN IE bytes from the airodump .cap. |
| `PqcVerdict.source` | derived | PROWL records whether the CSV or the beacon IE decided. |
| `PqcVerdict.wpa1_raw_hex` | airodump | Raw WPA1 IE bytes from the airodump .cap. |
| `ProbeTally.essids` | both | Probed network names; withheld unless the operator reveals them. |
| `ProbeTally.probes` | both | Count of probe requests the client sent. |
| `ProbeTally.redacted` | derived | PROWL redacts probe tallies by default. |
| `QueryColumn.id` | derived | PROWL metadata, not a capture field |
| `QueryColumn.sortable` | derived | PROWL metadata, not a capture field |
| `QueryDisclosure.fields` | derived | PROWL counts rows a collector-specific condition could not test. |
| `QueryDisclosureSegment.collector` | derived | PROWL counts rows a collector-specific condition could not test. |
| `QueryDisclosureSegment.field` | derived | PROWL counts rows a collector-specific condition could not test. |
| `QueryDisclosureSegment.reason` | derived | PROWL counts rows a collector-specific condition could not test. |
| `QueryDisclosureSegment.rows` | derived | PROWL counts rows a collector-specific condition could not test. |
| `QueryDisclosureSegment.scope` | derived | PROWL counts rows a collector-specific condition could not test. |
| `QueryDisclosureSegment.sessions` | derived | PROWL counts rows a collector-specific condition could not test. |
| `QueryFieldSpec.key` | derived | PROWL metadata, not a capture field |
| `QueryFieldSpec.ops` | derived | PROWL metadata, not a capture field |
| `QueryFieldSpec.type` | derived | PROWL metadata, not a capture field |
| `QueryFieldSpec.values` | derived | PROWL metadata, not a capture field |
| `QueryFields.default_dir` | derived | PROWL metadata, not a capture field |
| `QueryFields.default_sort` | derived | PROWL metadata, not a capture field |
| `QueryFields.sort_keys` | derived | PROWL metadata, not a capture field |
| `QueryFields.state_names` | derived | PROWL metadata, not a capture field |
| `QueryFields.version` | derived | PROWL metadata, not a capture field |
| `QueryLimits.max_conditions` | derived | PROWL metadata, not a capture field |
| `QueryLimits.max_groups` | derived | PROWL metadata, not a capture field |
| `QueryLimits.max_name_chars` | derived | PROWL metadata, not a capture field |
| `QueryLimits.max_query_bytes` | derived | PROWL metadata, not a capture field |
| `QueryLimits.max_value_chars` | derived | PROWL metadata, not a capture field |
| `QueryPage.limit` | derived | PROWL metadata, not a capture field |
| `QueryPage.offset` | derived | PROWL metadata, not a capture field |
| `QueryPage.scope_total` | derived | PROWL metadata, not a capture field |
| `QueryPage.total` | derived | PROWL metadata, not a capture field |
| `QueryRow.session_id` | derived | Internal session id assigned by PROWL. |
| `QueryRow.session_key` | both | Session key built by the engine from the capture folder or file name. |
| `QueryRow.session_name` | derived | PROWL metadata, not a capture field |
| `QuerySession.local_start` | derived | PROWL formats the start with the session display offset. |
| `QuerySession.name` | derived | PROWL metadata, not a capture field |
| `QuerySession.session_key` | both | Session key built by the engine from the capture folder or file name. |
| `ReportAsOf.local_start` | derived | PROWL formats the start with the session display offset. |
| `ReportAsOf.name` | derived | PROWL metadata, not a capture field |
| `ReportAsOf.session_key` | both | Session key built by the engine from the capture folder or file name. |
| `ReportCrossChange.bssid` | both | Device address from airodump CSV or the Kismet device key. |
| `ReportCrossChange.essid` | both | Airodump ESSID column or Kismet SSID. |
| `ReportCrossChange.hidden` | both | Set from an empty or cloaked SSID on either collector. |
| `ReportCrossChange.security_direction` | derived | PROWL direction of a security change. |
| `ReportCrossChange.security_from` | derived | PROWL normalised class on the earlier drive. |
| `ReportCrossChange.security_to` | derived | PROWL normalised class on the later drive. |
| `ReportCrossDrive.label` | derived | PROWL metadata, not a capture field |
| `ReportCrossDrive.role` | derived | PROWL metadata, not a capture field |
| `ReportCrossDrive.session_key` | both | Session key built by the engine from the capture folder or file name. |
| `ReportCrossSession.capped` | derived | PROWL flag for a capped change list. |
| `ReportCrossSession.changes_more` | derived | PROWL counts changes beyond the page. |
| `ReportCrossSession.changes_total` | derived | PROWL counts security changes. |
| `ReportCrossSession.coverage_radius_m` | derived | PROWL metadata, not a capture field |
| `ReportCrossSession.radius_is_default` | derived | PROWL metadata, not a capture field |
| `ReportCrossUnavailable.drive_count` | derived | PROWL counts the drives in scope. |
| `ReportCrossUnavailable.label` | derived | PROWL metadata, not a capture field |
| `ReportCrossUnavailable.reason` | derived | PROWL reason the cross-session comparison could not run. |
| `ReportCrossUnavailable.session_key` | both | Session key built by the engine from the capture folder or file name. |
| `ReportDelta.a` | derived | PROWL compared figure with its server-side difference. |
| `ReportDelta.a_na` | derived | PROWL records which collector cannot capture a compared figure. |
| `ReportDelta.a_of` | derived | PROWL compared figure with its server-side difference. |
| `ReportDelta.b` | derived | PROWL compared figure with its server-side difference. |
| `ReportDelta.b_na` | derived | PROWL records which collector cannot capture a compared figure. |
| `ReportDelta.b_of` | derived | PROWL compared figure with its server-side difference. |
| `ReportDelta.change` | derived | PROWL compared figure with its server-side difference. |
| `ReportDelta.key` | derived | PROWL compared figure with its server-side difference. |
| `ReportDelta.reason` | derived | PROWL compared figure with its server-side difference. |
| `ReportDetail.created_utc` | derived | PROWL metadata, not a capture field |
| `ReportDetail.definition` | derived | PROWL metadata, not a capture field |
| `ReportDetail.id` | derived | PROWL metadata, not a capture field |
| `ReportDetail.name` | derived | PROWL metadata, not a capture field |
| `ReportDetail.updated_utc` | derived | PROWL metadata, not a capture field |
| `ReportDetail.valid` | derived | PROWL metadata, not a capture field |
| `ReportLimits.max_name_chars` | derived | PROWL metadata, not a capture field |
| `ReportLimits.max_sections` | derived | PROWL metadata, not a capture field |
| `ReportLimits.max_text_chars` | derived | PROWL metadata, not a capture field |
| `ReportParseNote.csv_side` | derived | PROWL flag that a side was classified from the CSV only. |
| `ReportParseNote.ie_side` | derived | PROWL flag that a side was classified with beacon IE data. |
| `ReportQueryResult.capped` | derived | PROWL flag for a capped row list. |
| `ReportQueryResult.scope_total` | derived | PROWL counts rows in scope. |
| `ReportQueryResult.total` | derived | PROWL counts matching rows. |
| `ReportRefusal.error` | derived | PROWL metadata, not a capture field |
| `ReportRefusal.operand` | derived | PROWL metadata, not a capture field |
| `ReportRun.generated_utc` | derived | PROWL metadata, not a capture field |
| `ReportRunHeader.id` | derived | PROWL metadata, not a capture field |
| `ReportRunHeader.name` | derived | PROWL metadata, not a capture field |
| `ReportRunHeader.section_count` | derived | PROWL metadata, not a capture field |
| `ReportRunHeader.updated_utc` | derived | PROWL metadata, not a capture field |
| `ReportSavedQueryRef.canonical` | derived | PROWL metadata, not a capture field |
| `ReportSavedQueryRef.dir` | derived | PROWL metadata, not a capture field |
| `ReportSavedQueryRef.hide` | derived | PROWL metadata, not a capture field |
| `ReportSavedQueryRef.id` | derived | PROWL metadata, not a capture field |
| `ReportSavedQueryRef.name` | derived | PROWL metadata, not a capture field |
| `ReportSavedQueryRef.sort` | derived | PROWL metadata, not a capture field |
| `ReportScopeOut.from_` | derived | PROWL metadata, not a capture field |
| `ReportScopeOut.kind` | derived | PROWL metadata, not a capture field |
| `ReportScopeOut.to` | derived | PROWL metadata, not a capture field |
| `ReportSectionOut.delta_note` | derived | PROWL metadata, not a capture field |
| `ReportSectionOut.heading` | derived | PROWL metadata, not a capture field |
| `ReportSectionOut.index` | derived | PROWL metadata, not a capture field |
| `ReportSectionOut.radius_m` | derived | PROWL metadata, not a capture field |
| `ReportSectionOut.saved_query_id` | derived | PROWL metadata, not a capture field |
| `ReportSectionOut.text` | derived | PROWL metadata, not a capture field |
| `ReportSectionOut.type` | derived | PROWL metadata, not a capture field |
| `ReportSectionRefusal.error` | derived | PROWL metadata, not a capture field |
| `ReportSectionRefusal.kind` | derived | PROWL metadata, not a capture field |
| `ReportSectionRefusal.operand` | derived | PROWL metadata, not a capture field |
| `ReportSide.outside_scope` | derived | PROWL flag for a side outside the scope. |
| `ReportSide.status` | derived | PROWL status of the side of a section. |
| `ReportSummary.id` | derived | PROWL metadata, not a capture field |
| `ReportSummary.name` | derived | PROWL metadata, not a capture field |
| `ReportSummary.sections` | derived | PROWL metadata, not a capture field |
| `ReportSummary.updated_utc` | derived | PROWL metadata, not a capture field |
| `SavedQueryDetail.created_utc` | derived | PROWL metadata, not a capture field |
| `SavedQueryDetail.id` | derived | PROWL metadata, not a capture field |
| `SavedQueryDetail.name` | derived | PROWL metadata, not a capture field |
| `SavedQueryDetail.query` | derived | PROWL metadata, not a capture field |
| `SavedQueryDetail.updated_utc` | derived | PROWL metadata, not a capture field |
| `SavedQueryDetail.valid` | derived | PROWL metadata, not a capture field |
| `SavedQueryRefusal.error` | derived | PROWL metadata, not a capture field |
| `SavedQueryRefusal.operand` | derived | PROWL metadata, not a capture field |
| `SavedQuerySummary.id` | derived | PROWL metadata, not a capture field |
| `SavedQuerySummary.name` | derived | PROWL metadata, not a capture field |
| `SavedQuerySummary.updated_utc` | derived | PROWL metadata, not a capture field |
| `ServedCounts.aps` | derived | Count PROWL's read layer serves. |
| `ServedCounts.placeholder_aps` | derived | Count PROWL's read layer serves. |
| `ServedCounts.placeholder_stations` | derived | Count PROWL's read layer serves. |
| `SessionBlock.ap_estimates` | both | Access points with an estimated position. |
| `SessionBlock.aps` | both | Access points ingested from either collector. |
| `SessionBlock.clients` | both | Clients ingested from either collector. |
| `SessionBlock.clients_with_probes` | both | Clients that sent probe requests. |
| `SessionBlock.files` | derived | PROWL counts recorded source files. |
| `SessionBlock.files_mismatch` | derived | PROWL verifies source file hashes. |
| `SessionBlock.files_verified` | derived | PROWL verifies source file hashes. |
| `SessionBlock.gps_fixes` | both | Fixes in the ingested GPS route. |
| `SessionBlock.has_track` | both | Whether a GPS track was ingested for the session. |
| `SessionBlock.hidden_aps` | both | Set from an empty or cloaked SSID on either collector. |
| `SessionBlock.interp` | airodump | Sightings positioned by interpolation. |
| `SessionBlock.native` | kismet | Sightings Kismet positioned natively. |
| `SessionBlock.none` | airodump | Sightings with no position from the track pass. |
| `SessionBlock.pct_interp` | derived | PROWL computes the share. |
| `SessionBlock.pct_native` | derived | PROWL computes the share. |
| `SessionBlock.pct_none` | derived | PROWL computes the share. |
| `SessionBlock.pct_track` | derived | PROWL computes the share. |
| `SessionBlock.positioned_track` | airodump | Sightings positioned from the track tier. |
| `SessionBlock.randomized_clients` | derived | Computed from the locally administered bit of the client address. |
| `SessionBlock.runs` | both | Capture runs recorded for the session. |
| `SessionBlock.security` | derived | PROWL tallies its normalised security classes. |
| `SessionBlock.self_aps` | derived | PROWL flags the operator's own AP by BSSID. |
| `SessionBlock.session_id` | derived | Internal session id assigned by PROWL. |
| `SessionBlock.session_key` | both | Session key built by the engine from the capture folder or file name. |
| `SessionBlock.sightings` | both | Airodump sightings; Kismet logged packets. |
| `SessionBlock.stub_runs` | airodump | Airodump stub files skipped at ingest; Kismet has none. |
| `SessionBlock.track` | airodump | Sightings positioned from the track tier. |
| `SessionCard.airodump_restarts` | airodump | Kismet records no restarts. |
| `SessionCard.aps` | both | Access points ingested from either collector. |
| `SessionCard.aps_5ghz` | both | Counted from the band of ingested access points. |
| `SessionCard.clients` | both | Clients ingested from either collector. |
| `SessionCard.collector` | both | Free-text .meta version string; never parsed for the collector family. |
| `SessionCard.collector_kind` | derived | PROWL derives the family from the recorded capture file names. |
| `SessionCard.distance_driven_m` | derived | PROWL sums it over the GPS route. |
| `SessionCard.duration_s` | derived | PROWL derives it from the start and end times. |
| `SessionCard.end_utc` | both | Session end from the airodump .meta or the Kismet capture times. |
| `SessionCard.gps_fixes` | both | Fixes in the ingested GPS route. |
| `SessionCard.gps_gaps` | both | Counted over the GPS route; Kismet cards may show n/a. |
| `SessionCard.has_track` | both | Whether a GPS track was ingested for the session. |
| `SessionCard.ingested_utc` | derived | PROWL records the ingest time, not a capture field. |
| `SessionCard.local_start` | derived | PROWL formats the start with the session display offset. |
| `SessionCard.local_start_reason` | derived | PROWL explains a missing local start from the .meta rows. |
| `SessionCard.name` | derived | PROWL metadata, not a capture field |
| `SessionCard.placeholder_aps` | both | Counts stations filed under the all-zero BSSID placeholder. |
| `SessionCard.placeholder_bssids` | both | Placeholder addresses found in the capture. |
| `SessionCard.placeholder_stations` | both | Counts stations filed under the all-zero BSSID placeholder. |
| `SessionCard.session_id` | derived | Internal session id assigned by PROWL. |
| `SessionCard.session_key` | both | Session key built by the engine from the capture folder or file name. |
| `SessionCard.session_label` | derived | PROWL metadata, not a capture field |
| `SessionCard.start_utc` | both | Session start from the airodump .meta or the Kismet capture times. |
| `SessionCard.tz_offset_min` | both | Display offset from the .meta; NULL when no offset was recorded. |
| `SessionDeleteResult.snapshot` | derived | PROWL metadata, not a capture field |
| `SessionDeleteResult.snapshots_kept` | derived | PROWL metadata, not a capture field |
| `SessionImpact.snapshots_kept` | derived | PROWL metadata, not a capture field |
| `SessionLabelResult.name` | derived | PROWL metadata, not a capture field |
| `SessionLabelResult.session_id` | derived | PROWL metadata, not a capture field |
| `SessionLabelResult.session_key` | both | Session key built by the engine from the capture folder or file name. |
| `SessionLabelResult.session_label` | derived | PROWL metadata, not a capture field |
| `SessionLink.db` | derived | PROWL metadata, not a capture field |
| `SessionLink.state` | derived | PROWL metadata, not a capture field |
| `SessionLinkSession.display_name` | derived | PROWL metadata, not a capture field |
| `SessionLinkSession.ingested_utc` | derived | PROWL records the ingest time, not a capture field. |
| `SessionLinkSession.session_id` | derived | PROWL metadata, not a capture field |
| `SessionLinkSession.session_key` | both | Session key built by the engine from the capture folder or file name. |
| `SessionTombstone.deleted_utc` | derived | PROWL metadata, not a capture field |
| `SessionTombstone.id` | derived | PROWL metadata, not a capture field |
| `SessionTombstone.label` | derived | PROWL metadata, not a capture field |
| `SessionTombstone.session_key` | both | Session key built by the engine from the capture folder or file name. |
| `SpanState.reason` | derived | PROWL records why span is not captured or unknown. |
| `SpanState.state` | derived | PROWL records whether span is a value, not captured, or unknown. |
| `SpanState.value` | kismet | Diagonal of Kismet's location box in metres. |
| `Summary.aps` | both | Distinct access points across all sessions. |
| `Summary.clients` | both | Distinct clients across all sessions. |
| `Summary.collector_kinds` | derived | PROWL derives the families present from source_file names. |
| `Summary.gps_coverage` | derived | PROWL computes the figure. |
| `Summary.interp` | airodump | Sightings positioned by interpolation. |
| `Summary.native` | kismet | Sightings placed at Kismet's own GPS fix. |
| `Summary.pct_interp` | derived | PROWL computes the share. |
| `Summary.pct_native` | derived | PROWL computes the native share. |
| `Summary.pct_track` | derived | PROWL computes the share. |
| `Summary.sessions` | derived | PROWL metadata, not a capture field |
| `Summary.sessions_without_track` | derived | PROWL counts airodump sessions that lack a track; Kismet sessions are placed natively. |
| `Summary.sightings` | both | Airodump sightings plus Kismet logged packets. |
| `Summary.snapshots_kept` | derived | PROWL metadata, not a capture field |
| `Summary.track` | airodump | Sightings positioned from the track tier. |
| `ThresholdsBlock.max_gap` | derived | PROWL metadata, not a capture field |
| `ThresholdsBlock.max_implied_mph` | derived | PROWL metadata, not a capture field |
| `ThresholdsBlock.straight` | derived | PROWL metadata, not a capture field |
| `TrackStateEntry.code` | derived | PROWL computes it from the GPS route and the boundary file. |
| `TrackStateEntry.name` | derived | PROWL computes it from the GPS route and the boundary file. |
| `TrackStateEntry.near_boundary` | derived | PROWL computes it from the GPS route and the boundary file. |
| `TrackStateEntry.outside` | derived | PROWL computes it from the GPS route and the boundary file. |
| `TrackStates.fixes` | derived | PROWL counts GPS route fixes. |
| `TrackStates.kind` | derived | PROWL computes it from the GPS route and the boundary file. |
| `TrackStates.near_boundary_fixes` | derived | PROWL computes it from the GPS route and the boundary file. |
| `TrackStates.outside_fixes` | derived | PROWL computes it from the GPS route and the boundary file. |
| `TrackStates.tolerance_m` | derived | PROWL boundary tolerance, not a capture field. |
| `Uptime.bound_s` | derived | PROWL uptime bound. |
| `Uptime.samples` | airodump | Distinct TSF readings from the airodump .cap. |
| `Uptime.siblings_agree` | airodump | Sibling BSSID TSF agreement from the airodump .cap. |
| `Uptime.state` | derived | PROWL decides the uptime state. |
| `Uptime.uptime_s` | derived | PROWL computes uptime from the TSF. |
| `Uptime.verdict` | derived | PROWL verdict on the readings. |
| `UptimeReading.run` | airodump | Capture run number from the airodump .cap. |
| `UptimeReading.source` | airodump | Read from the airodump .cap or Kismet netxml export. |
| `UptimeReading.t_utc` | airodump | Capture time of the beacon from the airodump .cap. |
| `UptimeReading.tsf_hex` | airodump | Beacon TSF reading from the airodump .cap. |
| `UptimeReading.tsf_us` | airodump | Beacon TSF reading from the airodump .cap. |

## CSV and report export columns

| Field | Source | Note |
| --- | --- | --- |
| `compare_changes:BSSID` | both | Device address from airodump CSV or the Kismet device key. |
| `compare_changes:Change` | derived | PROWL security change wording. |
| `compare_changes:Direction` | derived | PROWL direction of a security change. |
| `compare_changes:ESSID` | both | Airodump ESSID column or Kismet SSID. |
| `compare_csv:<per-drive collector>` | derived | One column per drive holding that drive's collector family. |
| `compare_csv:<per-drive>` | derived | One column per drive in the comparison, holding PROWL's seen or coverage verdict. |
| `compare_csv:band` | both | Band from either collector, mirrors the schema field. |
| `compare_csv:baseline_key` | both | Session key of the baseline drive, built by the engine. |
| `compare_csv:best_power` | both | Strongest signal in dBm from either collector. |
| `compare_csv:bssid` | both | Device address from airodump CSV or the Kismet device key. |
| `compare_csv:channel` | both | Channel from either collector; -1 or blank is NULL. |
| `compare_csv:coverage_radius_m` | derived | PROWL metadata, not a capture field |
| `compare_csv:coverage_reason` | derived | PROWL coverage verdict reason. |
| `compare_csv:essid` | both | Airodump ESSID column or Kismet SSID. |
| `compare_csv:radius_is_default` | derived | PROWL metadata, not a capture field |
| `compare_csv:randomized` | derived | Computed from the locally administered bit of the address. |
| `compare_csv:security_class` | derived | PROWL normalised security class. |
| `compare_csv:security_direction` | derived | PROWL direction of a security change. |
| `compare_csv:security_from` | derived | PROWL normalised class on the earlier drive. |
| `compare_csv:security_not_compared` | derived | PROWL reviewed category that explains a security difference across collectors; blank when none. |
| `compare_csv:security_not_compared_from` | derived | PROWL baseline side's security class on a row whose difference the collector explains; blank otherwise. |
| `compare_csv:security_not_compared_to` | derived | PROWL comparison side's security class on a row whose difference the collector explains; blank otherwise. |
| `compare_csv:security_to` | derived | PROWL normalised class on the later drive. |
| `compare_csv:status` | derived | PROWL comparison status of the network across drives. |
| `compare_csv:vendor` | derived | Offline OUI lookup by PROWL; never run on a randomized address. |
| `query_csv:band` | both | Band from either collector, mirrors the schema field. |
| `query_csv:band_label` | derived | PROWL wording for the band. |
| `query_csv:bssid` | both | Device address from airodump CSV or the Kismet device key. |
| `query_csv:channel` | both | Channel from either collector; -1 or blank is NULL. |
| `query_csv:collector` | derived | The row's collector family; always written, even when the column is hidden. |
| `query_csv:err_basis` | both | Why the radius is what it is: the cross-check basis on a Kismet native row, interpolation, or n/a on measured rows. |
| `query_csv:err_m` | both | Error radius: the interpolation radius, or the derived track cross-check radius on a Kismet native row (unknown when not computed); n/a on measured rows, so never blank. |
| `query_csv:est_method` | both | Position method: airodump track tiers or Kismet native_peak. |
| `query_csv:first_seen_utc` | both | First sighting time from either collector. |
| `query_csv:hidden` | both | Hidden flag from an empty or cloaked SSID on either collector. |
| `query_csv:kismet_type` | kismet | The stored Kismet device type; n/a on airodump rows, unknown when none is stored. |
| `query_csv:last_seen_utc` | both | Last sighting time from either collector. |
| `query_csv:mobile` | kismet | true or false from the stored Kismet location box; n/a on airodump rows, unknown without a usable box. |
| `query_csv:pmf` | both | Protected-management-frames setting from either collector's beacon evidence; unknown when not decoded. |
| `query_csv:pmf_label` | derived | PROWL wording for the protected-management-frames setting. |
| `query_csv:power_dbm` | both | Strongest signal in dBm from either collector. |
| `query_csv:pqc` | derived | PROWL post-quantum bucket. |
| `query_csv:pqc_bits` | derived | PROWL security-bits estimate. |
| `query_csv:pqc_label` | derived | PROWL wording for the post-quantum bucket. |
| `query_csv:pqc_nist` | derived | PROWL NIST category. |
| `query_csv:security` | derived | PROWL normalised security class. |
| `query_csv:security_label` | derived | PROWL wording for the security class. |
| `query_csv:session_key` | both | Session key built by the engine from the capture folder or file name. |
| `query_csv:session_name` | derived | PROWL metadata, not a capture field |
| `query_csv:span_m` | kismet | Span in whole metres from the stored Kismet location box; n/a on airodump rows, unknown without a usable box. |
| `query_csv:ssid` | both | ESSID from the escaped network row; airodump ESSID or Kismet SSID. |
| `query_csv:state` | derived | PROWL geo verdict state. |
| `query_csv:state_label` | derived | PROWL wording for the geo verdict. |
| `query_csv:tier` | derived | PROWL tier label derived from the position method. |
| `query_csv:vendor` | derived | Offline OUI lookup by PROWL; never run on a randomized address. |
| `report_changes:bssid` | both | Device address from airodump CSV or the Kismet device key. |
| `report_changes:essid` | both | Airodump ESSID column or Kismet SSID. |
| `report_changes:hidden` | both | Set from an empty or cloaked SSID on either collector. |
| `report_changes:security_direction` | derived | PROWL direction of a security change. |
| `report_changes:security_from` | derived | PROWL normalised class on the earlier drive. |
| `report_changes:security_to` | derived | PROWL normalised class on the later drive. |
| `report_query:band` | both | Band from either collector, mirrors the schema field. |
| `report_query:best_power` | both | Strongest signal in dBm from either collector. |
| `report_query:bssid` | both | Device address from airodump CSV or the Kismet device key. |
| `report_query:channel` | both | Channel from either collector; -1 or blank is NULL. |
| `report_query:collector` | derived | The row's collector family, as the Collector column. |
| `report_query:essid` | both | Airodump ESSID column or Kismet SSID. |
| `report_query:first_seen` | both | First sighting time from either collector. |
| `report_query:kismet_type` | kismet | The stored Kismet device type; n/a on airodump rows. |
| `report_query:last_seen` | both | Last sighting time from either collector. |
| `report_query:mobile` | kismet | Yes or No from the stored Kismet location box; n/a on airodump rows. |
| `report_query:pmf` | both | Protected-management-frames setting from either collector's beacon evidence. |
| `report_query:pqc` | derived | PROWL post-quantum bucket. |
| `report_query:pqc_bits` | derived | PROWL security-bits estimate. |
| `report_query:pqc_nist` | derived | PROWL NIST category. |
| `report_query:security_class` | derived | PROWL normalised security class. |
| `report_query:session` | derived | PROWL metadata, not a capture field |
| `report_query:span_m` | kismet | Span in whole metres or kilometres from the stored Kismet location box; n/a on airodump rows. |
| `report_query:state` | derived | PROWL geo verdict state. |
| `report_query:tier` | derived | PROWL tier label derived from the position method. |
| `report_query:vendor` | derived | Offline OUI lookup by PROWL; never run on a randomized address. |

## Map feature properties

| Field | Source | Note |
| --- | --- | --- |
| `compare_map:band` | both | Band from either collector, mirrors the schema field. |
| `compare_map:best_power` | both | Strongest signal in dBm from either collector. |
| `compare_map:bssid` | both | Device address from airodump CSV or the Kismet device key. |
| `compare_map:coverage` | derived | PROWL coverage verdict of the network. |
| `compare_map:crosscheck_reason` | derived | Why a native position was not tested against the track, when it was not. |
| `compare_map:err_basis` | both | Why the radius is what it is: tested, session_p95, floor_untested, floor_no_route or interpolation; n/a on rows with no radius. |
| `compare_map:err_m` | both | Error radius: interpolation radius on airodump; derived from the track cross-check on Kismet native positions. |
| `compare_map:essid` | both | Airodump ESSID column or Kismet SSID. |
| `compare_map:est_method` | both | Position method: airodump track tiers or Kismet native_peak. |
| `compare_map:hidden` | both | Set from an empty or cloaked SSID on either collector. |
| `compare_map:is_self` | derived | PROWL flags the operator's own AP by BSSID. |
| `compare_map:kind` | derived | Map feature structure marker, not a capture field. |
| `compare_map:not_comparable` | derived | PROWL lists the drives whose value for a collector-specific field could not be compared. |
| `compare_map:radius_source_m` | derived | The residual or session p95 in metres the native radius was taken from. |
| `compare_map:randomized` | derived | Computed from the locally administered bit of the address. |
| `compare_map:security_class` | derived | PROWL normalised security class. |
| `compare_map:security_direction` | derived | PROWL direction of a security change. |
| `compare_map:security_from` | derived | PROWL normalised class on the earlier drive. |
| `compare_map:security_to` | derived | PROWL normalised class on the later drive. |
| `compare_map:seen_in` | derived | PROWL lists the drives that saw the network. |
| `compare_map:segments` | derived | Count of track segments PROWL drew. |
| `compare_map:session_key` | both | Session key built by the engine from the capture folder or file name. |
| `compare_map:status` | derived | PROWL comparison status of the network across drives. |
| `compare_map:varies` | derived | PROWL flags fields that differ between drives. |
| `compare_map:vendor` | derived | Offline OUI lookup by PROWL; never run on a randomized address. |
| `session_map:band` | both | Band from either collector, mirrors the schema field. |
| `session_map:best_power` | both | Strongest signal in dBm from either collector. |
| `session_map:bssid` | both | Device address from airodump CSV or the Kismet device key. |
| `session_map:crosscheck_reason` | derived | Why a native position was not tested against the track, when it was not. |
| `session_map:err_basis` | both | Why the radius is what it is: tested, session_p95, floor_untested, floor_no_route or interpolation; n/a on rows with no radius. |
| `session_map:err_m` | both | Error radius: interpolation radius on airodump; derived from the track cross-check on Kismet native positions. |
| `session_map:essid` | both | Airodump ESSID column or Kismet SSID. |
| `session_map:est_method` | both | Position method: airodump track tiers or Kismet native_peak. |
| `session_map:hidden` | both | Set from an empty or cloaked SSID on either collector. |
| `session_map:is_self` | derived | PROWL flags the operator's own AP by BSSID. |
| `session_map:kind` | derived | Map feature structure marker, not a capture field. |
| `session_map:locally_admin` | derived | Computed from the BSSID locally administered bit. |
| `session_map:mobile` | kismet | Mobile flag from the stored Kismet location box; n/a on airodump rows. |
| `session_map:pmf` | both | Protected-management-frames setting from either collector's beacon evidence; unknown when not decoded. |
| `session_map:radius_source_m` | derived | The residual or session p95 in metres the native radius was taken from. |
| `session_map:security_class` | derived | PROWL normalised security class. |
| `session_map:segments` | derived | Count of track segments PROWL drew. |
| `session_map:span_m` | kismet | Span in metres from the stored Kismet location box; n/a on airodump rows. |
| `session_map:vendor` | derived | Offline OUI lookup by PROWL; never run on a randomized address. |

## Map response keys

| Field | Source | Note |
| --- | --- | --- |
| `compare_map:ambiguous_placed_elsewhere` | derived | Count of ambiguous networks placed on another drive. |
| `compare_map:comparability` | derived | PROWL comparability findings. |
| `compare_map:coverage_radius_m` | derived | PROWL metadata, not a capture field |
| `compare_map:features` | derived | GeoJSON features PROWL built from the comparison. |
| `compare_map:headline` | derived | PROWL comparison headline figures. |
| `compare_map:omitted` | derived | Count of networks PROWL left off the map. |
| `compare_map:radius_is_default` | derived | PROWL metadata, not a capture field |
| `compare_map:sessions` | derived | PROWL metadata, not a capture field |
| `compare_map:sessions.collector_kind` | derived | PROWL derives the family from the recorded capture file names. |
| `compare_map:sessions.label` | derived | PROWL metadata, not a capture field |
| `compare_map:sessions.role` | derived | PROWL metadata, not a capture field |
| `compare_map:sessions.session_key` | both | Session key built by the engine from the capture folder or file name. |
| `compare_map:sessions.start_utc` | both | Session start from the airodump .meta or the Kismet capture times. |
| `compare_map:type` | derived | GeoJSON structure marker, not a capture field. |
| `session_map:ambiguous_aps` | derived | Count of access points PROWL could not place unambiguously. |
| `session_map:collector_kind` | derived | The session's collector family, from its capture file kind. |
| `session_map:features` | derived | GeoJSON features PROWL built from the session. |
| `session_map:floor_m` | derived | The smallest radius PROWL serves for a native position, in metres. |
| `session_map:outlier_m` | derived | The distance in metres beyond which a native position is drawn as an outlier. |
| `session_map:placeholder_aps` | derived | Count of placeholder pseudo-APs kept off the map. |
| `session_map:position_check_state` | kismet | Whether the track cross-check is a value, not applicable or unknown for this route map. Kismet-only availability: PROWL computes it from Kismet's fix and the GPS track, and an airodump session reads n/a. |
| `session_map:position_outlier_count` | derived | Count of drawn APs whose Kismet fix is more than the outlier distance from the track. |
| `session_map:position_outliers` | derived | Connector endpoints and distance for each outlier AP; no address. |
| `session_map:type` | derived | GeoJSON structure marker, not a capture field. |
| `session_map:unlocated_sightings` | derived | Count of sightings with no position. |
| `session_map:unpositioned_aps` | derived | Count of access points with no position. |

## Report summary rows

| Field | Source | Note |
| --- | --- | --- |
| `airodump_restarts` | airodump | Kismet records no restarts. |
| `aps` | both | Access points ingested from either collector. |
| `aps_5ghz` | both | Counted from the band of ingested access points. |
| `clients` | both | Clients ingested from either collector. |
| `distance_driven_m` | derived | PROWL sums it over the GPS route. |
| `duration_s` | derived | PROWL derives it from the start and end times. |
| `gps_fixes` | both | Fixes in the ingested GPS route. |
| `gps_gaps` | both | Counted over the GPS route; Kismet cards may show n/a. |
| `integrity` | derived | PROWL verifies source file hashes. |
| `integrity_verified` | derived | PROWL verifies source file hashes. |
| `kismet_alerts` | kismet | Count of Kismet's own alerts, listed in the row; not captured by airodump. |
| `kismet_remainder` | kismet | Devices Kismet logged that PROWL does not ingest. |
| `local_start` | both | Session start, shifted by the display offset the capture recorded. |
| `logged_packets_located` | kismet | The Kismet twin of sightings_located, counted over logged packets. |
| `sightings_located` | derived | PROWL computes the located share of sightings. |
