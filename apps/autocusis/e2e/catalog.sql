insert into cusis.snapshots(id,source_sha,scraped_at,source_scrapes,source_files)
values ('f6e65788-694e-473c-b9eb-083a9eea0985', repeat('e',40), '2026-11-22 12:00:00+00', '{}',1);
insert into cusis.current_snapshot(snapshot_id) values ('f6e65788-694e-473c-b9eb-083a9eea0985');
insert into cusis.subjects values ('f6e65788-694e-473c-b9eb-083a9eea0985','CSCI','Computer Science');
insert into cusis.courses(snapshot_id,code,subject,title,description,academic_career,units_min,units_max) values
  ('f6e65788-694e-473c-b9eb-083a9eea0985','CSCI1130','CSCI','Introduction to Computing','Fixture','Undergraduate',3,3),
  ('f6e65788-694e-473c-b9eb-083a9eea0985','CSCI2100','CSCI','Data Structures','Fixture','Undergraduate',3,3),
  ('f6e65788-694e-473c-b9eb-083a9eea0985','CSCI3100','CSCI','Software Engineering','Fixture','Undergraduate',2,4);
insert into cusis.offerings values
  ('f6e65788-694e-473c-b9eb-083a9eea0985','CSCI2100','2610','2026-27 Term 1',2026),
  ('f6e65788-694e-473c-b9eb-083a9eea0985','CSCI3100','2620','2026-27 Term 2',2026);
insert into cusis.sections values
  ('f6e65788-694e-473c-b9eb-083a9eea0985','CSCI2100','2610','101','A','LEC','A','known','',null,40,12,0,0,28,'Open'),
  ('f6e65788-694e-473c-b9eb-083a9eea0985','CSCI3100','2620','201','A','LEC','A','known','',null,40,12,0,0,28,'Open');
insert into cusis.meetings values
  ('f6e65788-694e-473c-b9eb-083a9eea0985','CSCI2100','2610','101',0,'Science Centre','Fixture Lecturer','','',null,2,600,650,array['2026-09-08'::date]),
  ('f6e65788-694e-473c-b9eb-083a9eea0985','CSCI3100','2620','201',0,'Science Centre','Fixture Lecturer','','',null,3,640,690,array['2027-01-13'::date]);
