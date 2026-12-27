# OnlineJudge 2.0

[![Python](https://img.shields.io/badge/python-3.12-blue.svg?style=flat-square)](https://www.python.org/)
[![Django](https://img.shields.io/badge/django-5.2-blue.svg?style=flat-square)](https://www.djangoproject.com/)
[![Django Rest Framework](https://img.shields.io/badge/django_rest_framework-3.18-blue.svg?style=flat-square)](http://www.django-rest-framework.org/)

> #### An onlinejudge system based on Python and Vue. [Demo](https://qduoj.com)

[中文文档](README-CN.md)

## Overview

+ Based on Docker; One-click deployment
+ Separated backend and frontend; Modular programming; Micro service
+ ACM/OI rule support; realtime/non-realtime rank support
+ Amazing charting and visualization
+ Template-problem support
+ More reasonable permission control
+ Multi-language support: `C`, `C++`, `OpenMP C++`, `Java`, `Python3`, `Golang`, `JavaScript`
+ Markdown & MathJax support
+ Contest participants IP limit(CIDR)

Main modules are available below:

+ Backend(Django): [https://github.com/QingdaoU/OnlineJudge](https://github.com/QingdaoU/OnlineJudge)
+ Frontend(Vue): [https://github.com/QingdaoU/OnlineJudgeFE](https://github.com/QingdaoU/OnlineJudgeFE)
+ Judger Sandbox(Seccomp): [https://github.com/QingdaoU/Judger](https://github.com/QingdaoU/Judger)
+ JudgeServer(A wrapper for Judger): [https://github.com/QingdaoU/JudgeServer](https://github.com/QingdaoU/JudgeServer)

## Installation

The image needs PostgreSQL 14 or later and Redis. [OnlineJudgeDeploy](https://github.com/QingdaoU/OnlineJudgeDeploy/tree/2.0)
shows how the containers fit together, but its `postgres:10` is too old for this version.

| variable | meaning |
| --- | --- |
| `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | database |
| `REDIS_HOST`, `REDIS_PORT`, `REDIS_PASSWORD` | Redis, the password is optional but recommended |
| `JUDGE_SERVER_TOKEN` | random secret, the same as `TOKEN` of the judge server. The container does not start without it |
| `ROOT_PASSWORD` | password of the first user `root`. Without it a random one is written to the log of the container at the first start |
| `FORCE_HTTPS` | redirect http to https |
| `LOWER_IP_HEADER` | if there is a proxy in front: the header with the address of the client, in lower case, like `x_real_ip`. Otherwise all users share one limit for failed logins |
| `CSRF_TRUSTED_ORIGINS` | only if a proxy changes the `Host` header: public addresses like `https://oj.example.com`, separated by commas. The website base URL in the admin page is always trusted |
| `SENTRY_DSN` | send errors to your own Sentry project. Off by default |

### SSO (OIDC / OAuth2)

Open the admin page -> Configuration -> **OIDC / OAuth2 (SSO) Config** to enable single sign-on:

1. Register a confidential client at your identity provider with the redirect URI shown in the admin page
   (by default `<website_base_url>/api/oidc/callback/`) and make sure `website_base_url` matches the public URL.
2. Enter the Issuer and click **Discover**, or fill in the Authorization, Token, Userinfo and JWKS URIs manually.
   For pure OAuth2 providers without an ID token, the JWKS URI is not required. All endpoints must use HTTPS
   (plain HTTP is only accepted for `localhost` / `127.0.0.1`).
3. Set `Client ID`, `Client Secret`, the scope, and the claim names used for subject (`sub` by default,
   use `id` for OAuth2 providers such as GitHub), username and email.
   The login flow uses Authorization Code + PKCE (S256) plus a session-bound `state` and `nonce`.
4. Choose **Unknown User Action**: reject logins for accounts that do not exist yet, or create a regular user
   automatically with an unusable password. Accounts are bound to the identity provider's subject claim
   (`oidc_sub`); an existing account is linked only when the provider returns a verified email matching it,
   and only if that account is not already bound. Username claims are never used for authentication, and
   the identity provider can never grant admin privileges.

`PyJWT[crypto]` is used to verify OIDC ID tokens (signature, issuer, audience, expiry and nonce).

### Upgrading from a version with Django 3.2

1. Back up the database, for example with `pg_dump`.
2. If PostgreSQL is older than 14, start a new version with an empty data directory and restore the backup there.
   A new image can not read the data directory of an older major version. With an old PostgreSQL the container stops
   before it changes anything.
3. Start the new image. It migrates the tables; users keep their passwords and sessions.
4. The languages are stored in the database. To get new compiler options and labels, run the following, which
   overwrites your own changes to the languages:
   `python3 manage.py shell -c "from options.options import SysOptions; SysOptions.reset_languages()"`

## Tests

They need PostgreSQL and Redis, see `oj/dev_settings.py` for the variables and `init_db.sh` for containers.

```bash
pip install -r deploy/requirements.txt
mkdir -p data/config && openssl rand -hex 32 > data/config/secret.key
python manage.py test
```

## Documents

[http://opensource.qduoj.com/](http://opensource.qduoj.com/)

## Screenshots

### Frontend:

![problem-list](https://user-images.githubusercontent.com/20637881/33372506-402022e4-d539-11e7-8e64-6656f8ceb75a.png)

![problem-details](https://user-images.githubusercontent.com/20637881/33372507-4061a782-d539-11e7-8835-076ddae6b529.png)

![statistic-info](https://user-images.githubusercontent.com/20637881/33372508-40a0c6ce-d539-11e7-8d5e-024541b76750.png)

![contest-list](https://user-images.githubusercontent.com/20637881/33372509-40d880dc-d539-11e7-9eba-1f08dcb6b9a0.png)

You can control the menu and chart status in rankings.

![acm-rankings](https://user-images.githubusercontent.com/20637881/33372510-41117f68-d539-11e7-9947-70e60bad3cf2.png)

![oi-rankings](https://user-images.githubusercontent.com/20637881/33372511-41d406fa-d539-11e7-9947-7a2a088785b0.png)

![status](https://user-images.githubusercontent.com/20637881/33372512-420ba240-d539-11e7-8645-594cac4a0b78.png)

![status-details](https://user-images.githubusercontent.com/20637881/33365523-787bd0ea-d523-11e7-953f-dacbf7a506df.png)

![user-home](https://user-images.githubusercontent.com/20637881/33365521-7842d808-d523-11e7-84c1-2e2aa0079f32.png)

### Admin: 

![admin-users](https://user-images.githubusercontent.com/20637881/33372516-42c34fda-d539-11e7-9f4e-5109477f83be.png)

![judge-server](https://user-images.githubusercontent.com/20637881/33372517-42faef9e-d539-11e7-9f17-df9be3583900.png)

![create-problem](https://user-images.githubusercontent.com/20637881/33372513-42472162-d539-11e7-8659-5497bf52dbea.png)

![create-contest](https://user-images.githubusercontent.com/20637881/33372514-428ab922-d539-11e7-8f68-da55dedf3ad3.png)

## Browser Support

Modern browsers(chrome, firefox) and Internet Explorer 10+.

## Thanks

+ I'd appreciate a star if you find this helpful.
+ Thanks to everyone that contributes to this project.
+ Special thanks to [heb1c](https://github.com/hebicheng), who has given us a lot of suggestions.

## License

[MIT](http://opensource.org/licenses/MIT)
