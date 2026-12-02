# ADR 0006: Bronze disposition is reported, not auto-deleted

Status: accepted

Silver is rebuilt from the full bronze history. Deleting expired bronze would lose that history until silver becomes incremental, so script 06 reports eligible rows and rule M1 fails once any exist. Making silver incremental is the prerequisite for enabling deletion.
