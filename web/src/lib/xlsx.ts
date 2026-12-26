import { crc32 } from 'node:zlib'

/** 표 하나짜리 엑셀 파일. 모든 칸을 글자로 적으므로 '='로 시작하는 값도 수식이 되지 않고, 학번의 앞자리 0도 남는다 */
export function xlsx(sheet: string, rows: string[][]): Buffer {
  const type = 'application/vnd.openxmlformats-officedocument.spreadsheetml'
  const office = 'http://schemas.openxmlformats.org'
  const link = (kind: string, target: string) => `<Relationships xmlns="${office}/package/2006/relationships"><Relationship Id="r1" Type="${office}/officeDocument/2006/relationships/${kind}" Target="${target}"/></Relationships>`
  return zip({
    '[Content_Types].xml': `<Types xmlns="${office}/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/book.xml" ContentType="${type}.sheet.main+xml"/><Override PartName="/sheet.xml" ContentType="${type}.worksheet+xml"/></Types>`,
    '_rels/.rels': link('officeDocument', 'book.xml'),
    '_rels/book.xml.rels': link('worksheet', 'sheet.xml'),
    'book.xml': `<workbook xmlns="${office}/spreadsheetml/2006/main" xmlns:r="${office}/officeDocument/2006/relationships"><sheets><sheet name="${escape(sheet)}" sheetId="1" r:id="r1"/></sheets></workbook>`,
    'sheet.xml': `<worksheet xmlns="${office}/spreadsheetml/2006/main"><sheetData>${rows.map((r) => `<row>${r.map((v) => `<c t="inlineStr"><is><t xml:space="preserve">${escape(v)}</t></is></c>`).join('')}</row>`).join('')}</sheetData></worksheet>`,
  })
}

const NAMES: Record<string, string> = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }
// XML에 넣을 수 없는 제어 문자는 버린다
const escape = (text: string) => text.replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\ufffe\uffff]/g, '').replace(/[&<>"]/g, (c) => NAMES[c] as string)

/** 압축하지 않고 묶기만 한 ZIP */
function zip(files: Record<string, string>): Buffer {
  const bodies: Buffer[] = []
  const index: Buffer[] = []
  let at = 0
  for (const [path, text] of Object.entries(files)) {
    const name = Buffer.from(path)
    const body = Buffer.from(`<?xml version="1.0" encoding="UTF-8" standalone="yes"?>${text}`)
    // 필요한 버전 2.0, 표시와 압축 없음, 시각 0, 날짜 1980-01-01
    const common = Buffer.alloc(26)
    ;[20, 0, 0, 0, 0x21].forEach((n, i) => common.writeUInt16LE(n, i * 2))
    ;[crc32(body), body.length, body.length].forEach((n, i) => common.writeUInt32LE(n, 10 + i * 4))
    common.writeUInt16LE(name.length, 22)
    const start = Buffer.alloc(4)
    start.writeUInt32LE(at)
    bodies.push(Buffer.from('PK\x03\x04'), common, name, body)
    index.push(Buffer.from('PK\x01\x02\x14\x00', 'latin1'), common, Buffer.alloc(10), start, name)
    at += 4 + common.length + name.length + body.length
  }
  const list = Buffer.concat(index)
  const end = Buffer.alloc(22)
  end.write('PK\x05\x06', 'latin1')
  const n = Object.keys(files).length
  end.writeUInt16LE(n, 8)
  end.writeUInt16LE(n, 10)
  end.writeUInt32LE(list.length, 12)
  end.writeUInt32LE(at, 16)
  return Buffer.concat([...bodies, list, end])
}
