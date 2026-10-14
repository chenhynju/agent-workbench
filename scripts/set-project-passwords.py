"""Rotate only this project's two login accounts; never print the password."""
import json
import re
from pathlib import Path

from importlib.machinery import SourceFileLoader

helper = SourceFileLoader("production_tools", "scripts/production-tools.py").load_module()
password = json.loads(Path("password-change.local.json").read_text(encoding="utf-8"))["password"]
if len(password) < 12:
    raise SystemExit("Production password must have at least twelve characters")
program = """const {PrismaClient}=require('@prisma/client');const bcrypt=require('bcryptjs');
let raw='';process.stdin.on('data',d=>raw+=d);process.stdin.on('end',async()=>{
const prisma=new PrismaClient({datasources:{db:{url:process.env.DATABASE_ADMIN_URL}}});
try{const {password}=JSON.parse(raw);const hash=await bcrypt.hash(password,12);
const result=await prisma.user.updateMany({where:{email:{in:['owner@agent.purelamp.uk','reviewer@agent.purelamp.uk']}},data:{passwordHash:hash,tokenVersion:{increment:1}}});
if(result.count!==2)throw Error('Expected two project accounts');console.log('Two project login accounts updated; old sessions revoked');}
catch(e){console.error(e.message);process.exitCode=1;}finally{await prisma.$disconnect();}});
"""
import base64
encoded = base64.b64encode(program.encode()).decode()
command = ("cd /opt/agent-workbench/releases/20261013-office1 && docker compose --env-file /opt/agent-workbench/shared/.env.production "
           "-f compose.backend.yaml -f compose.office.yaml run --rm --no-deps -T console-migrate node -e "
           '"eval(Buffer.from(\'' + encoded + "','base64').toString())\"")
with helper.connect() as client:
    stdin, stdout, stderr = client.exec_command(command, timeout=60)
    stdin.write(json.dumps({"password": password}))
    stdin.channel.shutdown_write()
    output = stdout.read().decode(errors="replace")
    if stdout.channel.recv_exit_status():
        raise SystemExit("Project password update failed")
    print(output.strip())
credentials = Path("production-login.local.txt")
text = credentials.read_text(encoding="utf-8-sig")
text = re.sub(r"(?m)^密码\s*[：:].*$", lambda match: "密码：" + password, text)
credentials.write_text(text, encoding="utf-8")
Path("password-change.local.json").unlink()
print("Local private login record updated")
