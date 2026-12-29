# Frontend

Giao diện quản lý xưởng video: React 19, Vite 8, TypeScript, Tailwind 4, react-router-dom 7.
Chín trang, tiếng Việt, nền tối.

Tài liệu tổng quan ở [../README.md](../README.md). Endpoint mà frontend gọi ở
[../docs/API.md](../docs/API.md).

## Chạy

```bash
cd frontend
npm install        # chỉ lần đầu
npm run dev        # http://localhost:5173
```

| Lệnh | Ý nghĩa |
| --- | --- |
| `npm run dev` | Vite dev server, cổng 5173, hot reload |
| `npm run build` | `tsc -b` rồi `vite build`, xuất ra `dist/` |
| `npm run preview` | Phục vụ thử bản `dist/` |
| `npm test` | `vitest run` — 18 test |
| `npm run test:watch` | vitest chế độ watch |
| `npm run lint` | oxlint |

Backend phải chạy ở cổng 8000 thì các trang mới có dữ liệu. `start.bat` ở thư mục gốc mở cả hai.

### Proxy

`vite.config.ts` chuyển tiếp hai prefix sang backend, nên trong code không có host tuyệt đối và
không gặp CORS khi dev:

```ts
server: {
  port: 5173,
  proxy: {
    '/api': 'http://127.0.0.1:8000',
    '/media': 'http://127.0.0.1:8000',
  },
}
```

Cùng file này chứa cấu hình vitest:

```ts
test: {
  environment: 'jsdom',
  include: ['src/**/*.test.{ts,tsx}'],
}
```

Lưu ý `defineConfig` được import từ `vitest/config`, không phải từ `vite` — import từ `vite` thì
khối `test` bị bỏ qua.

## Cấu trúc

```
frontend/
  index.html            shell HTML, mount #root
  vite.config.ts        plugin react + tailwindcss, proxy, cấu hình vitest
  tsconfig.json         điều phối hai project reference bên dưới
  tsconfig.app.json     src/
  tsconfig.node.json    vite.config.ts
  .oxlintrc.json        plugin react/typescript/oxc
  package.json
  public/
    favicon.svg
    icons.svg
    fonts/              BeVietnamPro-Regular.ttf, BeVietnamPro-Medium.ttf
  src/
    main.tsx            createRoot + StrictMode + BrowserRouter
    App.tsx             sidebar ba nhóm + <Routes> chín route
    index.css           @import tailwindcss, @font-face, @theme token, focus ring
    lib/
      api.ts            hàm api<T>(), ApiError, interface dữ liệu, hàm gọi từng endpoint
      format.ts         formatDuration
      useDoctor.ts      hook nạp báo cáo doctor, có reload()
    components/
      PageShell.tsx     PageShell + EmptyState
      ui.tsx            Field, Button, TextInput, Select, Toggle
      StatusDot.tsx     chấm màu + nhãn Ổn/Cảnh báo/Lỗi
      FrameMark.tsx     FrameGlyph (logo) + FrameMark (khung 9:16 có vùng an toàn)
    pages/              Dashboard, Factory, Channels, Captions, Clips, Music, Outputs, Schedule, Settings
```

File test nằm cạnh file được test: `api.test.ts`, `format.test.ts`, `StatusDot.test.tsx`,
`PageShell.test.tsx`.

## Hệ thiết kế

Giao diện tuân theo redline của repo `unslop`. Đây là ràng buộc, không phải gợi ý: mọi trang mới
phải nằm trong hệ này.

### Màu

Toàn bộ màu là token trong `@theme` của `src/index.css`. Component **không** viết mã màu trực
tiếp.

| Token | Giá trị | Vai trò |
| --- | --- | --- |
| `--color-deep` | `#0f0f10` | nền sâu nhất: sidebar, lòng khung 9:16 |
| `--color-surface` | `#141415` | nền trang |
| `--color-panel` | `#19191b` | nền khối nội dung, bảng, nút ghost |
| `--color-raised` | `#232325` | nền phần tử nổi: ô nhập liệu, mục nav đang chọn |
| `--color-edge` | `#2a2a2c` | mọi đường viền |
| `--color-ink` | `#ededed` | chữ chính |
| `--color-ink-dim` | `#a1a1a6` | chữ phụ |
| `--color-ink-mute` | `#85858b` | nhãn, meta, tiêu đề cột |
| `--color-accent` | `#e0a458` | **một** màu nhấn duy nhất: logo, điểm nhấn chọn lọc |
| `--color-pos` | `#4cc38a` | trạng thái ổn |
| `--color-warn` | `#d29922` | trạng thái cảnh báo |
| `--color-neg` | `#e5484d` | trạng thái lỗi, hành vi xoá |

Không có màu thứ năm cho trạng thái, không có gradient, không có shadow mờ, không có glow.

### Chữ

| Mục | Giá trị |
| --- | --- |
| Họ font | Be Vietnam Pro, fallback `ui-sans-serif, system-ui` |
| Trọng số | **chỉ 400 và 500**, nạp từ `public/fonts/` bằng `@font-face` |
| Cỡ chữ gốc | 14px, dòng 20px (đặt trên `body`) |
| Tiêu đề trang | 28px, `leading-[1.15]`, trọng số 500 |
| Nhãn và meta | 12px (`text-xs`), màu `ink-mute` |
| Số liệu, đường dẫn, phiên bản | `font-mono` để cột thẳng hàng |

Không dùng chữ in hoa để trang trí, không dùng nghiêng, không dùng emoji.

### Khoảng cách và hình khối

| Mục | Giá trị |
| --- | --- |
| Lưới | bội số 4px (`gap-1` = 4, `p-3` = 12, `px-8` = 32) |
| Bo góc | 8px cho control (`rounded-lg`), 12px cho card/bảng (`rounded-xl`), 16px cho modal |
| Chiều cao control | 36px (`h-9`), nút phụ 32px (`h-8`) |
| Bề rộng nội dung | tối đa 1440px, lề ngang 32px |
| Sidebar | 256px (`w-64`), header và footer cao 56px (`h-14`) |

Card chứa control thì bo góc ngoài lớn hơn trong: card `rounded-xl` (12) chứa nút `rounded-lg`
(8).

### Chuyển động

Một đường easing duy nhất, khai báo trong `@theme`:

```css
--default-transition-timing-function: cubic-bezier(0.22, 1, 0.36, 1);
```

Thời lượng 150ms. Nút liệt kê rõ thuộc tính được transition
(`transition-[color,background-color,border-color,opacity,transform]`) thay vì `transition-all`,
và phản hồi nhấn bằng `active:scale-[0.98]`. Không có animation vào trang, không có hiệu ứng
xuất hiện dần.

### Focus

Vòng focus dùng chung cho mọi phần tử tương tác, đặt trong `index.css`:

```css
:where(a, button, input, select, textarea):focus-visible {
  outline: 2px solid var(--color-ink-mute);
  outline-offset: 2px;
}
```

Đừng xoá outline mặc định mà không thay bằng thứ tương đương. Kiểm tra bằng cách tab qua từng
trang.

### FrameMark

Chữ ký thị giác của product: khung 9:16 (`aspect-9/16`) với ba vạch đứt nét đánh dấu vùng an
toàn thật của reel — trên 13%, dưới 19.3%, phải 13% (tương ứng `y` 250–1550 trên 1920 và chừa
140px trên 1080). Bên trong là hai thanh mờ mô phỏng hai dòng chữ.

`FrameMark` xuất hiện trong `EmptyState` để trang trống vẫn nói được điều gì đó về product.
`FrameGlyph` là bản thu nhỏ 14×18 dùng làm logo ở sidebar.

## Component dùng chung

### `PageShell`

```tsx
<PageShell
  title="Kho nhạc"
  subtitle="Nhạc nền trong assets/music"
  actions={<Button variant="primary">Quét thư mục nhạc</Button>}
>
  {/* nội dung trang */}
</PageShell>
```

Mọi trang đều bắt đầu bằng `PageShell`. `subtitle` và `actions` là tuỳ chọn; khi không truyền thì
phần tử tương ứng không được render (test có kiểm tra điều này). Nút thao tác của trang đặt trong
`actions`, không đặt lẫn vào nội dung.

### `EmptyState`

```tsx
<EmptyState
  lead="Chưa ghép được video"
  detail="Trang này sẽ cho bạn chọn kênh, chọn cách làm rồi xem trước vài ứng viên trước khi xuất file."
  frameLabel="1080 × 1920 · 30 giây"
/>
```

Dùng cho trang hoặc khối chưa có dữ liệu. `lead` nói rõ *chưa có gì*, `detail` nói rõ *trang này
sẽ làm gì*. Không dùng chữ "Coming soon", không dùng skeleton giả, không để trang trắng.

### `Button`

Ba biến thể, chiều cao và padding nằm trong từng biến thể để tránh xung đột thứ tự CSS:

| Biến thể | Dùng khi nào |
| --- | --- |
| `primary` | hành động chính của trang, mỗi khung nhìn chỉ nên có một |
| `ghost` | hành động phụ, mặc định khi không truyền `variant` |
| `quiet` | hành động trên từng dòng (Sửa, Xoá), chữ `ink-mute`, hover sang `neg` |

### `TextInput`, `Select`, `Field`, `Toggle`

`TextInput` và `Select` dùng chung một chuỗi class (`controlClass`): cao 36px, nền `raised`,
viền `edge`, focus đổi viền sang `ink-mute`. `Field` bọc nhãn 12px phía trên control. `Toggle`
là checkbox dùng `accent-accent`.

### `StatusDot`

Nhận `status: 'ok' | 'warn' | 'fail'`, render chấm màu 8px và nhãn `Ổn` / `Cảnh báo` / `Lỗi`.
`whitespace-nowrap` để cột trạng thái trong bảng thẳng hàng.

## Gọi API

Mọi request đi qua `src/lib/api.ts`. Component không gọi `fetch` trực tiếp.

```ts
export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(BASE + path, init)
  if (!res.ok) {
    throw new ApiError(res.status, await res.text())
  }
  return res.json() as Promise<T>
}
```

`ApiError` giữ `status` và `message` là body thô của backend. Với lỗi nghiệp vụ, body là
`{"detail":"Không tìm thấy kênh"}`; với lỗi validate, body là JSON mảng của pydantic. Khi hiển
thị cho người dùng, đọc `detail` nếu có thay vì in cả chuỗi JSON.

Mỗi endpoint có một hàm mỏng và một `interface` đi kèm (`Channel`, `Caption`, `MusicTrack`,
`DoctorReport`...). Đổi shape ở backend thì sửa interface ở đây trong cùng một commit.

### Mẫu nạp dữ liệu trong trang

```tsx
useEffect(() => {
  let alive = true
  listChannels()
    .then((next) => { if (alive) setChannels(next) })
    .catch((exc: unknown) => { if (alive) fail(exc) })
  return () => { alive = false }
}, [])
```

Cờ `alive` tránh `setState` sau khi unmount. Không gọi hàm async rồi `setState` đồng bộ ngay
trong thân effect — oxlint sẽ báo `react/set-state-in-effect`.

## Chín trang

| Route | Trang | Dữ liệu | Trạng thái |
| --- | --- | --- | --- |
| `/` | Bảng điều khiển | `/api/doctor` qua `useDoctor` | Hoạt động một phần; khối thống kê chờ Phase 7 |
| `/factory` | Xưởng sản xuất | — | `EmptyState`, chờ Phase 6 |
| `/outputs` | Thành phẩm | — | `EmptyState`, chờ Phase 7 |
| `/schedule` | Lịch chạy | — | `EmptyState`, chờ Phase 7 |
| `/channels` | Kênh | `/api/channels`, `/api/channels/templates` | Hoạt động: danh sách card, tạo, sửa, xoá |
| `/captions` | Caption | `/api/channels/{id}/captions` | Hoạt động: chọn kênh, thêm, sửa, bật/tắt, xoá |
| `/clips` | Clip | — | `EmptyState`, chờ Phase 2 |
| `/music` | Nhạc | `/api/music`, `/api/music/scan` | Hoạt động: quét, bảng, xoá |
| `/settings` | Cài đặt | `/api/doctor` | Hoạt động: 14 mục kiểm tra, nút chạy lại |

Sidebar chia ba nhóm: **Vận hành** (Bảng điều khiển, Xưởng sản xuất, Thành phẩm, Lịch chạy),
**Kho nội dung** (Kênh, Caption, Clip, Nhạc), **Hệ thống** (Cài đặt). Danh sách nằm trong hằng
`GROUPS` của `App.tsx`.

## TypeScript

Ba file cấu hình: `tsconfig.json` chỉ chứa hai `references`, `tsconfig.app.json` cho `src/`,
`tsconfig.node.json` cho `vite.config.ts`.

Các cờ đang bật: `noUnusedLocals`, `noUnusedParameters`, `erasableSyntaxOnly`,
`noFallthroughCasesInSwitch`, `verbatimModuleSyntax`, `moduleResolution: bundler`,
`allowImportingTsExtensions`, `noEmit`. `strict` **chưa bật** (xem
[../docs/DECISIONS.md](../docs/DECISIONS.md)).

Hệ quả thực tế khi viết code:

- Import kiểu phải viết `import type { ... }`.
- Không dùng `enum`, namespace, hay tham số property (`constructor(private x: number)`).
- Biến và tham số không dùng sẽ làm `npm run build` fail.
- Không dùng `any`; thiếu kiểu thì khai báo `interface` cạnh interface của API.

## Lint

`.oxlintrc.json` bật plugin `react`, `typescript`, `oxc` với hai rule cấu hình riêng:

```json
{
  "react/rules-of-hooks": "error",
  "react/only-export-components": ["warn", { "allowConstantExport": true }]
}
```

Mục tiêu là 0 error và 0 warning. Hiện `npm run lint` không có error nhưng còn 4 warning
`react(set-state-in-effect)` ở các trang nạp dữ liệu; không chặn build.

## Test

18 test trong bốn file:

| File | Số test | Phủ gì |
| --- | --- | --- |
| `src/lib/format.test.ts` | 7 | `formatDuration`, `mediaOutUrl` (Windows/relative), `hashtagLabel` |
| `src/lib/api.test.ts` | 3 | prefix `/api`, truyền `init` nguyên trạng, `ApiError` kèm status |
| `src/components/StatusDot.test.tsx` | 4 | ba trạng thái đúng nhãn và đúng class màu, nhãn không xuống dòng |
| `src/components/PageShell.test.tsx` | 4 | `PageShell` render đủ/không render thừa, `EmptyState` render chữ và khung 9:16 với ba vạch an toàn |

Chi tiết cách viết, cách stub `fetch` và cách scope query class: [../docs/TESTING.md](../docs/TESTING.md).

## Chưa có gì

- Chưa có trình phát video trong trang; nút xem mở file ở tab mới.
- Chưa có tìm kiếm/sắp xếp nâng cao ở Thành phẩm; chỉ có lọc kênh/trạng thái và phân trang.
- Chưa có E2E test và chưa có test cho các trang CRUD.
- Chưa có đăng bài tự động lên nền tảng — bạn tải file và đăng thủ công.
- Template karaoke vẫn dùng timeline 30 giây cố định trong file ASS.
