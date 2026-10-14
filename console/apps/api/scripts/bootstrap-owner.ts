import 'dotenv/config';
import { PrismaClient } from '@prisma/client';
import * as bcrypt from 'bcryptjs';
import { ProvisioningService } from '../src/modules/provisioning/provisioning.service';
const prisma = new PrismaClient({datasources:{db:{url:process.env.DATABASE_ADMIN_URL}}});
async function main() {
  const emails=[process.env.BOOTSTRAP_OWNER_EMAIL,process.env.BOOTSTRAP_REVIEWER_EMAIL];
  const passwords=[process.env.BOOTSTRAP_OWNER_PASSWORD,process.env.BOOTSTRAP_REVIEWER_PASSWORD];
  if(emails.some(x=>!x)||passwords.some(x=>!x||x.length<12)) throw new Error('Explicit strong bootstrap credentials required');
  if(await prisma.user.count()>0){console.log('Existing users preserved; bootstrap skipped.');return;}
  const hashes=await Promise.all(passwords.map(x=>bcrypt.hash(x!,12)));
  await prisma.$transaction(async tx=>{
    const org=await tx.organization.create({data:{name:'Agent Workbench',slug:'agent-workbench'}});
    const roles=await new ProvisioningService().cloneTemplateRoles(tx,org.id);
    for(let i=0;i<2;i++){
      const user=await tx.user.create({data:{email:emails[i]!,name:i===0?'部署管理员':'报告审批者',passwordHash:hashes[i],emailVerifiedAt:new Date()}});
      const membership=await tx.membership.create({data:{userId:user.id,organizationId:org.id}});
      const roleId=roles.get(i===0?'OWNER':'REVIEWER');if(!roleId) throw new Error('Permission templates missing');
      await tx.membershipRole.create({data:{membershipId:membership.id,roleId}});
    }
  });
  console.log('Two operator-provisioned production accounts created; no mail sent; credentials never logged.');
}
main().catch(error=>{console.error(error.message);process.exitCode=1;}).finally(()=>prisma.$disconnect());
