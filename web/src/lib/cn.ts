import { type ClassValue, clsx } from 'clsx'
import { twMerge } from 'tailwind-merge'

/** 조건에 따라 고른 클래스를 합친다. 같은 성질을 바꾸는 것은 뒤에 적은 것이 이긴다 */
export const cn = (...inputs: ClassValue[]) => twMerge(clsx(inputs))
