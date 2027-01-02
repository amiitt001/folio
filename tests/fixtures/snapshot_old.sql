create table sections(id integer primary key,doc text,num text,title text,page int,body text,unique(doc,num));
insert into sections(doc,num,title,page,body) values
 ('DPDP','5','Notice',2,'5. Every request for consent shall be accompanied by a notice.'),
 ('DPDP','6','Consent',2,'6. Consent shall be free, specific and informed.'),
 ('DPDP','14','Right to nominate',7,'14. A Data Principal shall have the right to nominate.'),
 ('DPR','6','Reasonable security safeguards',3,'6. A Data Fiduciary shall retain logs for one year.');
