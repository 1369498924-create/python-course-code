const api = require('../../接口/接口请求.js');
const haptic = require('../../功能实现/轻震动.js');
const theme = require('../../功能实现/主题.js');

const 预设顺序 = ['forest', 'cloud', 'dusk'];

function 预览图标(base) {
  return ['拍照识别', '智能推荐', '营养打卡'].map(name => base + '/' + name + '.png');
}

function 预设列表() {
  return 预设顺序.map(key => {
    const preset = theme.PRESETS[key];
    return {
      key,
      name: preset.name,
      kicker: preset.kicker,
      desc: preset.desc,
      background: preset.background,
      coverClass: 'cover-' + key,
      previewIcons: 预览图标(preset.quickBase)
    };
  });
}

Page({
  data: {
    presets: [],
    currentKey: 'forest',
    currentName: '松林晨雾',
    currentBg: '',
    customPreview: '',
    customImageUrl: '',
    saving: false,
    uploading: false,
    guideOpen: false,
    widgetStyle: 'orbit',
    widgetStyles: [
      { key: 'orbit', name: '浮岛光环', desc: '图标轻轻悬浮，外圈缓慢转动' },
      { key: 'jelly', name: '果冻弹跳', desc: '圆润果冻感，点击会回弹' },
      { key: 'sticker', name: '贴纸手账', desc: '斜贴纸轮廓，带手账阴影' },
      { key: 'capsule', name: '胶囊灯带', desc: '拉长胶囊底托，像一条灯带' }
    ],

    // 自定义壁纸裁剪
    cropOpen: false,
    cropStep: 'adjust',
    cropSrc: '',
    cropPreviewSrc: '',
    cropAreaW: 0,
    cropAreaH: 0,
    cropBaseW: 0,
    cropBaseH: 0,
    cropImgW: 0,
    cropImgH: 0,
    cropImgLeft: 0,
    cropImgTop: 0,
    cropScale: 1,
    exportW: 720,
    exportH: 1280
  },

  onLoad() {
    this.setData({ presets: 预设列表() });
    this.loadTheme();
    this.读取组件花样();
  },

  读取组件花样() {
    let style = 'orbit';
    try { style = wx.getStorageSync('widgetStyle') || 'orbit'; } catch (e) {}
    this.setData({ widgetStyle: style });
  },

  选择组件花样(e) {
    const key = e.currentTarget.dataset.key;
    if (!key) return;
    haptic.medium ? haptic.medium() : haptic.light();
    try { wx.setStorageSync('widgetStyle', key); } catch (err) {}
    this.setData({ widgetStyle: key });
    wx.showToast({ title: '已换上新的组件花样', icon: 'none' });
  },

  切换说明() {
    haptic.light();
    this.setData({ guideOpen: !this.data.guideOpen });
  },

  noop() {},

  loadTheme() {
    const cached = theme.cachedState();
    if (cached) this.应用当前(cached, false);

    api.getHomeTheme().then(res => {
      const data = (res && res.data) ? res.data : (res || {});
      const state = theme.stateOf(data.theme, data.imageUrl, data.imageData);
      this.应用当前(state, false);
      if (data.imageData) {
        this.setData({ customPreview: data.imageData });
      } else if (data.imageUrl) {
        this.setData({
          customPreview: theme.fullUrl(data.imageUrl),
          customImageUrl: data.imageUrl
        });
      } else if (state.hasCustomPhoto) {
        this.setData({ customPreview: state.background });
      }
    }).catch(() => {
      // 读取失败时保留缓存 / 默认主题
    });
  },

  应用当前(state, 提示) {
    if (!state) return;
    const patch = {
      currentKey: state.key,
      currentName: state.name,
      currentBg: state.background,
      saving: false
    };
    if (state.key === 'custom') {
      patch.customPreview = state.background;
      if (state.imageUrl) patch.customImageUrl = state.imageUrl;
    }
    this.setData(patch);
    theme.applyHomeChrome(state);
    if (提示) {
      haptic.success();
      wx.showToast({ title: '已换好', icon: 'none' });
    }
  },

  选择预设(e) {
    if (this.data.saving || this.data.uploading) return;
    const key = e.currentTarget.dataset.key;
    if (!key || !theme.PRESETS[key] || key === 'custom') return;
    if (key === this.data.currentKey) {
      wx.showToast({ title: '正在使用这套主题', icon: 'none' });
      return;
    }
    haptic.light();
    this.保存主题(key, '', '');
  },

  切换壁纸模式(e) {
    if (this.data.saving || this.data.uploading) return;
    const key = e.currentTarget.dataset.key;
    if (key !== 'minimal' && key !== 'dark') return;
    haptic.light();
    // 再点一次就关闭，回到默认松林晨雾，行为像开关
    this.保存主题(this.data.currentKey === key ? 'forest' : key, '', '');
  },

  保存主题(key, imageUrl, imageData) {
    this.setData({ saving: true });
    api.updateHomeTheme({ theme: key, imageUrl: imageUrl || '' }).then(res => {
      const data = (res && res.data) ? res.data : (res || {});
      const state = theme.stateOf(
        data.theme || key,
        data.imageUrl || imageUrl,
        data.imageData || imageData
      );
      theme.cacheState(state);
      this.应用当前(state, true);
    }).catch(err => {
      this.setData({ saving: false });
      wx.showToast({ title: (err && err.message) || '保存失败，请重试', icon: 'none' });
    });
  },

  壁纸操作() {
    if (this.data.saving || this.data.uploading) return;
    if (this.data.currentKey !== 'custom' && this.data.customPreview && this.data.customImageUrl) {
      haptic.light();
      this.保存主题('custom', this.data.customImageUrl, '');
      return;
    }
    this.选择照片();
  },

  选择照片() {
    if (this.data.saving || this.data.uploading) return;
    haptic.light();
    const 选图 = callback => {
      if (wx.chooseMedia) {
        wx.chooseMedia({
          count: 1,
          mediaType: ['image'],
          sourceType: ['album', 'camera'],
          sizeType: ['compressed'],
          success: res => {
            const file = res.tempFiles && res.tempFiles[0];
            if (file && file.tempFilePath) callback(file.tempFilePath);
          }
        });
        return;
      }
      wx.chooseImage({
        count: 1,
        sizeType: ['compressed'],
        sourceType: ['album', 'camera'],
        success: res => {
          if (res.tempFilePaths && res.tempFilePaths[0]) callback(res.tempFilePaths[0]);
        }
      });
    };
    选图(path => this.openCrop(path));
  },

  openCrop(path) {
    if (!path) return;
    const 窗口 = wx.getWindowInfo ? wx.getWindowInfo() : wx.getSystemInfoSync();
    const rpx = (窗口.windowWidth || 375) / 750;
    const areaW = Math.round(440 * rpx);
    const areaH = Math.round(areaW * 16 / 9);
    wx.getImageInfo({
      src: path,
      success: info => {
        const 原宽 = Number(info.width) || areaW;
        const 原高 = Number(info.height) || areaH;
        const baseScale = Math.max(areaW / 原宽, areaH / 原高);
        const baseW = 原宽 * baseScale;
        const baseH = 原高 * baseScale;
        this._原图 = { w: 原宽, h: 原高 };
        this.setData({
          cropOpen: true,
          cropStep: 'adjust',
          cropSrc: path,
          cropPreviewSrc: '',
          cropAreaW: areaW,
          cropAreaH: areaH,
          cropBaseW: baseW,
          cropBaseH: baseH,
          cropScale: 1,
          cropImgW: baseW,
          cropImgH: baseH,
          cropImgLeft: (areaW - baseW) / 2,
          cropImgTop: (areaH - baseH) / 2
        });
      },
      fail: () => wx.showToast({ title: '读不到这张照片，换一张试试', icon: 'none' })
    });
  },

  updateCrop(scale, left, top) {
    const baseW = this.data.cropBaseW;
    const baseH = this.data.cropBaseH;
    const dispW = baseW * scale;
    const dispH = baseH * scale;
    const areaW = this.data.cropAreaW;
    const areaH = this.data.cropAreaH;
    const 最小左 = areaW - dispW;
    const 最小上 = areaH - dispH;
    const 左 = Math.min(0, Math.max(最小左, left));
    const 上 = Math.min(0, Math.max(最小上, top));
    this.setData({
      cropScale: scale,
      cropImgW: dispW,
      cropImgH: dispH,
      cropImgLeft: 左,
      cropImgTop: 上
    });
  },

  cropTouchStart(e) {
    const touches = e.touches || [];
    if (!touches.length) return;
    if (touches.length >= 2) {
      const dx = touches[0].clientX - touches[1].clientX;
      const dy = touches[0].clientY - touches[1].clientY;
      this._手势 = {
        type: 'pinch',
        dist: Math.max(1, Math.sqrt(dx * dx + dy * dy)),
        scale: this.data.cropScale,
        left: this.data.cropImgLeft,
        top: this.data.cropImgTop,
        anchorX: (this.data.cropAreaW / 2 - this.data.cropImgLeft) / Math.max(1, this.data.cropImgW),
        anchorY: (this.data.cropAreaH / 2 - this.data.cropImgTop) / Math.max(1, this.data.cropImgH)
      };
      return;
    }
    this._手势 = {
      type: 'pan',
      x: touches[0].clientX,
      y: touches[0].clientY,
      left: this.data.cropImgLeft,
      top: this.data.cropImgTop
    };
  },

  cropTouchMove(e) {
    const g = this._手势;
    if (!g) return;
    const touches = e.touches || [];
    if (g.type === 'pinch' && touches.length >= 2) {
      const dx = touches[0].clientX - touches[1].clientX;
      const dy = touches[0].clientY - touches[1].clientY;
      const dist = Math.max(1, Math.sqrt(dx * dx + dy * dy));
      const scale = Math.max(1, Math.min(4, g.scale * dist / g.dist));
      const left = this.data.cropAreaW / 2 - g.anchorX * this.data.cropBaseW * scale;
      const top = this.data.cropAreaH / 2 - g.anchorY * this.data.cropBaseH * scale;
      this.updateCrop(scale, left, top);
      return;
    }
    if (g.type === 'pan' && touches.length === 1) {
      const dx = touches[0].clientX - g.x;
      const dy = touches[0].clientY - g.y;
      this.updateCrop(this.data.cropScale, g.left + dx, g.top + dy);
    }
  },

  cropTouchEnd() {
    this._手势 = null;
  },

  cancelCrop() {
    this.setData({ cropOpen: false, cropStep: 'adjust', cropSrc: '', cropPreviewSrc: '' });
  },

  reselectCrop() {
    this.setData({ cropOpen: false, cropStep: 'adjust', cropSrc: '', cropPreviewSrc: '' });
    this.选择照片();
  },

  backToAdjust() {
    this.setData({ cropStep: 'adjust' });
  },

  previewCrop() {
    if (!this.data.cropSrc || !this.data.cropBaseW) return;
    wx.showLoading({ title: '生成预览' });
    const query = wx.createSelectorQuery().in(this);
    query.select('#cropCanvas').fields({ node: true, size: true }).exec(res => {
      const canvas = res && res[0] && res[0].node;
      if (!canvas) {
        wx.hideLoading();
        wx.showToast({ title: '裁剪画布没准备好，请重试', icon: 'none' });
        return;
      }
      const W = this.data.exportW;
      const H = this.data.exportH;
      canvas.width = W;
      canvas.height = H;
      const ctx = canvas.getContext('2d');
      const img = canvas.createImage();
      img.onload = () => {
        const 原图 = this._原图 || { w: img.width, h: img.height };
        const dispW = this.data.cropImgW;
        const dispH = this.data.cropImgH;
        const sx = Math.max(0, -this.data.cropImgLeft / dispW * 原图.w);
        const sy = Math.max(0, -this.data.cropImgTop / dispH * 原图.h);
        const sw = Math.min(原图.w - sx, this.data.cropAreaW / dispW * 原图.w);
        const sh = Math.min(原图.h - sy, this.data.cropAreaH / dispH * 原图.h);
        ctx.clearRect(0, 0, W, H);
        ctx.drawImage(img, sx, sy, sw, sh, 0, 0, W, H);
        wx.canvasToTempFilePath({
          canvas,
          x: 0,
          y: 0,
          width: W,
          height: H,
          destWidth: W,
          destHeight: H,
          fileType: 'jpg',
          quality: 0.86,
          success: out => {
            wx.hideLoading();
            this.setData({ cropStep: 'preview', cropPreviewSrc: out.tempFilePath });
          },
          fail: () => {
            wx.hideLoading();
            wx.showToast({ title: '预览生成失败，请再试一次', icon: 'none' });
          }
        });
      };
      img.onerror = () => {
        wx.hideLoading();
        wx.showToast({ title: '照片读取失败，请换一张', icon: 'none' });
      };
      img.src = this.data.cropSrc;
    });
  },

  applyCrop() {
    const path = this.data.cropPreviewSrc;
    if (!path) {
      this.setData({ cropStep: 'adjust' });
      return;
    }
    this.setData({ cropOpen: false, cropStep: 'adjust', cropSrc: '', cropPreviewSrc: '' });
    this.上传壁纸(path);
  },

  上传壁纸(path) {
    const 原预览 = this.data.customPreview;
    this.setData({ uploading: true, customPreview: path });

    api.uploadHomeThemeImage(path).then(res => {
      const data = (res && res.data) ? res.data : (res || {});
      if (!data.url) throw new Error('上传后没有拿到壁纸地址');
      return api.updateHomeTheme({ theme: 'custom', imageUrl: data.url }).then(res => {
        const saved = (res && res.data) ? res.data : (res || {});
        return {
          url: data.url,
          imageData: saved.imageData || data.imageData || ''
        };
      });
    }).then(result => {
      const state = theme.stateOf('custom', result.url, result.imageData);
      theme.cacheState(state);
      this.setData({
        uploading: false,
        currentKey: 'custom',
        currentName: state.name,
        currentBg: state.background,
        customPreview: state.background,
        customImageUrl: result.url
      });
      haptic.success();
      wx.showToast({ title: '壁纸已换好', icon: 'none' });
    }).catch(err => {
      this.setData({ uploading: false, customPreview: 原预览 });
      wx.showToast({ title: (err && err.message) || '壁纸上传失败', icon: 'none' });
    });
  },

  恢复默认() {
    if (this.data.saving || this.data.uploading) return;
    haptic.light();
    this.保存主题('forest', '', '');
  }
});
