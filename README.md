# redbot-verification

Simple Redbot cog for manual member verification.

## What it does

1. When someone joins the server:
   - They automatically get the **Unverified** role
   - The bot DMs them:  
     `Hey! To get verified in the server, please DM **@catman365**.`

2. You (or any admin) run:
   ```
   [p]verify @user
   ```
   - Removes the Unverified role
   - Gives the Member role
   - DMs the user: `You have been verified. Welcome!`

## Installation

```bash
[p]repo add verification https://github.com/DaMeowMan/redbot-verification
[p]cog install verification verification
[p]load verification
```

## Setup (one-time)

1. Create two roles in your server:
   - `unverified`
   - `Member`

2. Make sure the bot's highest role is **above** both of those roles.

3. Run these commands:

```
[p]verisetup unverified @unverified
[p]verisetup member @Member
```

4. Check the settings anytime with:

```
[p]verisetup show
```

## Commands

| Command | Description | Permission |
|---------|-------------|------------|
| `[p]verify @user` | Verify a member | Manage Roles / Admin |
| `[p]verisetup unverified @role` | Set the Unverified role | Manage Server |
| `[p]verisetup member @role` | Set the Member role | Manage Server |
| `[p]verisetup show` | Show current role settings | Manage Server |

## Notes

- The bot needs **Manage Roles** permission.
- If a user has DMs closed, the join message and verification message will silently fail (they still get the roles).
- Only people with Manage Roles (or Admin) can use `[p]verify`.
