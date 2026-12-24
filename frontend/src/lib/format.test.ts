import { describe, expect, it } from 'vitest'
import { formatDuration, hashtagLabel, libraryMediaUrl, mediaOutUrl } from './format'

describe('formatDuration', () => {
  it('hiển thị phút và giây, giây luôn hai chữ số', () => {
    expect(formatDuration(0)).toBe('0:00')
    expect(formatDuration(5)).toBe('0:05')
    expect(formatDuration(65)).toBe('1:05')
  })

  it('làm tròn phần giây lẻ của file nhạc', () => {
    expect(formatDuration(95.0334)).toBe('1:35')
    expect(formatDuration(95.6)).toBe('1:36')
  })

  it('giữ phút vượt quá 60 vì nhạc nền không cần hiển thị giờ', () => {
    expect(formatDuration(3600)).toBe('60:00')
  })
})

describe('mediaOutUrl', () => {
  it('đổi đường dẫn Windows tuyệt đối thành URL media', () => {
    expect(mediaOutUrl('D:\\Projects\\video-tool\\out\\2026-11-18\\video.mp4')).toBe(
      '/media/out/2026-11-18/video.mp4',
    )
  })

  it('mã hoá khoảng trắng và chấp nhận đường dẫn tương đối', () => {
    expect(mediaOutUrl('out/2026-11-18/my video.mp4')).toBe(
      '/media/out/2026-11-18/my%20video.mp4',
    )
  })

  it('trả null khi không có path hoặc path nằm ngoài out/', () => {
    expect(mediaOutUrl(null)).toBeNull()
    expect(mediaOutUrl('cache/clips/a.mp4')).toBeNull()
  })
})

describe('libraryMediaUrl', () => {
  it('tạo URL video và nhạc, mã hoá ký tự đặc biệt', () => {
    expect(libraryMediaUrl('D:\\cache\\clips\\a #1.mp4', 'video')).toBe('/media/cache/clips/a%20%231.mp4')
    expect(libraryMediaUrl('assets/music/chill/bài?.mp3', 'audio')).toBe('/media/assets/music/chill/b%C3%A0i%3F.mp3')
  })
  it('không phục vụ đường dẫn ngoài kho hoặc đi ngược thư mục', () => {
    expect(libraryMediaUrl(null, 'video')).toBeNull()
    expect(libraryMediaUrl('D:/private/a.mp4', 'video')).toBeNull()
    expect(libraryMediaUrl('cache/clips/../a.mp4', 'video')).toBeNull()
  })
})

describe('hashtagLabel', () => {
  it('không nhân đôi dấu thăng', () => {
    expect(hashtagLabel('#chill')).toBe('#chill')
    expect(hashtagLabel('chill')).toBe('#chill')
  })
})
