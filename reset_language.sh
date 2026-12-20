docker exec -it paralleljudgeserver-oj-backend-1 python3 manage.py shell -c "from options.options import SysOptions; SysOptions.reset_languages(); print([l['name'] for l in SysOptions.languages])"
