# Sports Monitor

Sports Monitor is an eisy/IoX plugin that provides live sports scores,
game schedules, team records and game results for home automation.

## Features

- Monitor up to 32 teams simultaneously.
- Support for 11 professional and collegiate sports leagues.
- Automatic team discovery from ESPN.
- Individual IoX nodes with 21 status fields per team.
- Live scores, game status, game clock and possession.
- Season records, rankings and upcoming game information.
- Adaptive polling with 30-second intervals during live games.
- Secure HTTPS configuration interface.
- Add, rename and remove teams without restarting the plugin.
- Administrator password management and recovery.
- Automatic web server recovery.
- Persistent configuration and eisy-ui system backup compatibility.
- No ESPN account or API key required.

## Supported Leagues

| Sport | Leagues |
|---|---|
| Football | NFL, NCAA Football |
| Basketball | NBA, WNBA, NCAA Men's Basketball, NCAA Women's Basketball |
| Baseball | MLB, NCAA Baseball |
| Hockey | NHL |
| Soccer | MLS, English Premier League |

## Installation

1. Install Sports Monitor from the eisy-ui Plugin Store.
2. Start the plugin.
3. Open the secure configuration interface:

   https://YOUR-EISY-IP:8770

4. Create an administrator password.
5. Log in using the username `admin`.
6. Select a league and add the teams you want to monitor.

Each configured team automatically receives its own IoX node.

## Automation Possibilities

- Receive notifications before a game begins.
- Activate team-colored lighting when a game starts.
- Celebrate scoring changes with lighting or sound effects.
- Trigger victory celebrations when a team wins.
- Receive reminders before home games.
- Monitor game progress, scores and season records.

## Adaptive Polling

| Game Status or Time Until Game | Polling Interval |
|---|---|
| No upcoming game | 12 hours |
| More than 24 hours | 60 minutes |
| Within 24 hours | 15 minutes |
| Within 1 hour | 5 minutes |
| Within 5 minutes | 30 seconds |
| Live game | 30 seconds |
| Unconfirmed game time | 60 minutes |
| Data retrieval failure | 60 seconds |

Actual update intervals may vary with network conditions,
ESPN response times and the number of monitored teams.

## Documentation

See the [Sports Monitor User Guide](PLUGIN_GUIDE.html) for complete
installation instructions, configuration, IoX node fields,
automation examples, password recovery and troubleshooting.

## Network Requirements

- Outbound HTTPS access to ESPN.
- TCP port 8770 for the local configuration interface.
- TCP port 18770 for the internal loopback backend.

Only one instance of Sports Monitor should be installed per eisy.

## Data Source

Sports Monitor uses unofficial, publicly accessible ESPN JSON endpoints.
Their availability, accuracy and continued operation are not guaranteed.

Sports Monitor is an independent home automation plugin and is not
affiliated with or endorsed by ESPN or any sports league.

## Version

Current version: 1.0.0

See [CHANGELOG.md](CHANGELOG.md) for release history.
