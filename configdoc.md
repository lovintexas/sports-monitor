# Sports Monitor — Configuration Help

**Important: Configuration is managed through the Sports Monitor web interface, not this plugin Configuration page.**

All configuration changes should be made through the web interface at **https://YOUR-EISY-IP:8770**. Settings entered there are automatically synchronized to the plugin Configuration page and displayed here for reference. **Do not edit configuration parameters directly in plugin**, as those changes may be overwritten.

Sports Monitor is configured through its secure web interface. No ESPN account or API key is required.

## Initial Setup

1. Install and start Sports Monitor from the eisy-ui Plugin Store.
2. Open a browser and navigate to:

   **https://YOUR-EISY-IP:8770**

3. Accept the local HTTPS certificate warning if prompted.
4. Create an administrator password on first use.
5. Log in with username **admin** and your password.
6. Select a sports league and add the teams you want to monitor.

## Managing Teams

- Monitor up to **32 teams** across 11 supported leagues.
- Add, rename, or remove teams from the web dashboard.
- Each team receives its own IoX node automatically.
- Use the **Copy** button on a team's dashboard card to copy its full IoX node address.

## Game Information

Team nodes provide live scores, schedules, game status, opponents, and TV broadcast information.

TV Network and TV Market fields are available for current/most recent, next, and last games.

Live games are polled approximately every 30 seconds.

## Additional Documentation

[Sports Monitor User Guide](https://lovintexas.github.io/sports-monitor/)

[GitHub Repository](https://github.com/lovintexas/sports-monitor)
