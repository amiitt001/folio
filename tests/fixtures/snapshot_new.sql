create table sections(id integer primary key,doc text,num text,title text,page int,body text,unique(doc,num));
-- DPDP 5 is only reflowed and moved to another page, DPDP 6 is reworded,
-- DPDP 14 is gone, DPDP 14A is new and DPR 6 is untouched.
insert into sections(doc,num,title,page,body) values
 ('DPDP','5','Notice',3,'5. Every request for consent shall be
   accompanied  by a notice.'),
 ('DPDP','6','Consent',3,'6. Consent shall be free, specific, informed and unambiguous.'),
 ('DPDP','14A','Right to portability',8,'14A. A Data Principal may move her data.'),
 ('DPR','6','Reasonable security safeguards',3,'6. A Data Fiduciary shall retain logs for one year.');
