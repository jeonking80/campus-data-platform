'use server'

import { redirect } from 'next/navigation'
import { remember, STUDENT_SEARCH } from '@/lib/search'

export async function search(form: FormData) {
  redirect(await remember(form, STUDENT_SEARCH, ['department', 'status']))
}
