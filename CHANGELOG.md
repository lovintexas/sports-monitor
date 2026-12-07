# Changelog

## Version 1.2.0 - TV Broadcast Information

- Added TV Network and TV Market fields for current/most recent, next, and last games.
- Added 56 broadcast network names with IoX enumeration support.
- Added National, Regional, Mixed, and Unknown TV Market classifications.
- Improved NFL FOX/CBS classification to avoid incorrectly identifying regional games as national.
- Preserved broadcast information when ESPN live updates omit it.
- Renamed Current Game labels to Current/Most Recent Game.
- Preserved existing IoX driver IDs, node addresses, and program compatibility.
- No additional ESPN requests or changes to polling frequency.

## Version 1.1.0 - Opponent Names and Node Addresses

### Sports Monitoring

- Added Last Game Opponent (GV23).
- Added Next Game Opponent (GV24).
- Added Current Game Opponent (GV25).
- Built-in directory of 1,519 unique opponents across 11 leagues.
- Permanent opponent identifiers for future directory expansion.
- Opponent names supported in IoX notification variable substitution.
- No additional ESPN API requests or polling changes.

### Web Configuration

- Full IoX node address displayed on each configured team card.
- Copy button for convenient clipboard copying.
- Automatic detection and formatting of the installed plugin slot.
- Existing node addresses and saved configuration remain unchanged.

### Documentation

- Updated README and HTML user guide.
- Added opponent notification substitution examples.
- Documented all 26 team node drivers.

## Version 1.0.0 - Initial Release

### Sports Monitoring

- Support for 11 professional and collegiate sports leagues.
- Automatic ESPN team discovery.
- Support for up to 32 monitored teams.
- Individual IoX team nodes with 21 status fields.
- Controller node with aggregate monitoring status.
- Live scores, game status, rankings and season records.
- Upcoming game timestamps, countdowns and locations.
- Adaptive polling based on game proximity and status.
- Shared scoreboard caching.
- Automatic retries following data retrieval failures.
- Retention of previously retrieved data during connection failures.

### Web Configuration

- HTTPS configuration interface on port 8770.
- League selection and searchable team discovery.
- Live team addition, renaming and deletion.
- Team dashboard with automatic refresh.
- Manual polling controls.
- Persistent configuration through the plugin configuration system.
- Compact dashboard snapshots to reduce communication overhead.

### Security

- First-time administrator password setup.
- Salted PBKDF2 password hashing.
- Authenticated sessions with inactivity expiration.
- Administrator password changes.
- SSH-assisted password recovery with expiring recovery codes.
- Automatic generation of slot-specific recovery instructions.

### Reliability

- Synchronized profile installation and node creation.
- Confirmed node deletion handling.
- Automatic web server recovery watchdog.
- Web server restart and port binding recovery.
- Automatic restoration of configured teams after restart.
- Restricted file permissions with explicit eisy-ui backup access.
- System backup compatibility verified on eisy.

### Documentation

- Comprehensive HTML user guide.
- IoX field descriptions and enumerated values.
- Adaptive polling documentation.
- Example IoX automation programs.
- Installation, security and troubleshooting instructions.
