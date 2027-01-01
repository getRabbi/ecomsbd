/** "Good morning / afternoon / evening" by the hour in Dhaka. */
export function greetingKey(date: Date): 'sh.morning' | 'sh.afternoon' | 'sh.evening' {
  const hour = Number(new Intl.DateTimeFormat('en-GB', { hour: 'numeric', hourCycle: 'h23', timeZone: 'Asia/Dhaka' }).format(date));
  if (hour < 12) return 'sh.morning';
  if (hour < 17) return 'sh.afternoon';
  return 'sh.evening';
}
