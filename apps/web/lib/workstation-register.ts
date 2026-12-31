/** Importing this module adds the Workstation's own words to the dictionary (see `workstation-strings.ts`). */
import { registerStrings } from './i18n';
import { workstationBn, workstationEn } from './workstation-strings';

registerStrings(workstationEn, workstationBn);
