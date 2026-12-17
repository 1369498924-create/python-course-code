const api = require('../../接口/接口请求.js');

// 微信同声传译：AI 问答页语音输入，录音结束后直接转成文字。
// 目前先不加载 WechatSI，避免插件未授权导致小程序启动失败；授权后再打开下面两行即可。
let 语音插件 = null;
// try { 语音插件 = requirePlugin('WechatSI'); } catch (e) { 语音插件 = null; }

// 对话记录两处都存：本机一份（打开秒显），服务器一份（换手机、清缓存也不丢）。
// 服务器那份就是后台「问答记录」看的那张表，用户和管理员看的是同一批数据。
const 会话键 = 'qaHistory_v1';
const 清空键 = 'qaClearedAt';
const 最多保留 = 60;

function 现在(d) {
  d = d || new Date();
  const p = n => (n < 10 ? '0' : '') + n;
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' +
    p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
}

const 欢迎语 = () => ({
  role: 'ai',
  text: '我是你的营养顾问。今天的摄入、缺口、推荐我都看得到，直接问就行。',
  intent: '',
  source: ''
});

Page({
  data: {
    messages: [],
    input: '',
    sending: false,
    recording: false,
    recognizing: false,
    scrollInto: '',
    quick: [
      '我今天吃了多少热量',
      '今天超标了没',
      '晚饭吃什么',
      '我缺什么营养',
      '麻辣香锅多少卡'
    ]
  },

  onLoad() {
    const messages = this.读会话();
    this.setData({
      messages,
      scrollInto: 'qa-' + (messages.length - 1)
    });
    this.拉云端();
    this.初始化语音();
  },

  onShow() {
    // 从别的页面回来时，若期间没有新内容，仍滚到最新一条
    if (this.data.messages.length) {
      this.setData({ scrollInto: 'qa-' + (this.data.messages.length - 1) });
    }
  },

  onUnload() {
    if (this.data.recording && this.语音识别) {
      try { this.语音识别.stop(); } catch (e) {}
    }
  },

  onHide() {
    if (this.data.recording) this.结束语音();
  },

  读会话() {
    let 存 = [];
    try { 存 = wx.getStorageSync(会话键) || []; } catch (e) { 存 = []; }
    if (!Array.isArray(存) || !存.length) return [欢迎语()];
    return 存.slice(-最多保留);
  },

  存会话(list) {
    try { wx.setStorageSync(会话键, list.slice(-最多保留)); } catch (e) {}
  },

  // 从服务器把自己以前问过的拉回来。本机那份先显示，云端回来再覆盖成完整的；
  // 拉不到（没网、没登录）就继续用本机那份，不弹错误打扰用户。
  拉云端() {
    if (this.data.sending) return;
    let after = '';
    try { after = wx.getStorageSync(清空键) || ''; } catch (e) { after = ''; }
    api.getAiHistory(after, 最多保留).then(res => {
      const list = (res && res.data && res.data.items) || [];
      if (!list.length || this.data.sending) return;
      const messages = [欢迎语()];
      list.forEach(item => {
        const 问 = String(item.question || '').trim();
        const 答 = String(item.answer || '').trim();
        if (问) messages.push({ role: 'me', text: 问 });
        if (答) messages.push({ role: 'ai', text: 答, source: item.source || '' });
      });
      if (messages.length <= 1) return;
      this.setData({
        messages,
        scrollInto: 'qa-' + (messages.length - 1)
      });
      this.存会话(messages);
    }).catch(() => {});
  },

  清空对话() {
    if (this.data.sending) {
      wx.showToast({ title: '等这条回答完再清', icon: 'none' });
      return;
    }
    wx.showModal({
      title: '清空对话',
      content: '清完之后你这边只留一句欢迎语，之前的问答不再显示（后台仍保留记录，用来检查回答质量）。',
      confirmText: '清空',
      confirmColor: '#1f5d3f',
      success: res => {
        if (!res.confirm) return;
        try { wx.removeStorageSync(会话键); } catch (e) {}
        // 记一条“从这一刻起算”的时间线，下次拉云端只拉这之后的，不会再翻出旧对话。
        // 加 2 秒是防手机和服务器差一两秒，把刚问完的那条又捞回来。
        try { wx.setStorageSync(清空键, 现在(new Date(Date.now() + 2000))); } catch (e) {}
        this.setData({ messages: [欢迎语()], scrollInto: 'qa-0' });
        wx.showToast({ title: '已清空', icon: 'none' });
      }
    });
  },

  初始化语音() {
    if (!语音插件) return;
    try {
      this.语音识别 = 语音插件.getRecordRecognitionManager();
      this.语音识别.onStart = () => {
        this.setData({ recording: true, recognizing: false });
      };
      this.语音识别.onRecognize = res => {
        if (res && res.result) this.setData({ input: res.result });
      };
      this.语音识别.onStop = res => {
        this.识别完成((res && res.result) || '');
      };
      this.语音识别.onError = err => {
        this.setData({ recording: false, recognizing: false });
        wx.showToast({ title: (err && err.msg) || '语音识别失败，请重试', icon: 'none' });
      };
    } catch (e) {
      this.语音识别 = null;
    }
  },

  // 按住麦克风说话，松开后识别并直接发送
  开始语音() {
    if (this.data.recording || this.data.sending) return;
    if (!this.语音识别) {
      wx.showToast({ title: '语音插件不可用，请先用键盘输入', icon: 'none' });
      return;
    }
    this.setData({ recording: true, recognizing: false });
    try {
      this.语音识别.start({ lang: 'zh_CN', duration: 60000 });
    } catch (e) {
      this.setData({ recording: false });
      wx.showToast({ title: '录音启动失败，请检查麦克风权限', icon: 'none' });
    }
  },

  结束语音() {
    if (!this.data.recording) return;
    this.setData({ recording: false, recognizing: true });
    try {
      this.语音识别.stop();
    } catch (e) {
      this.setData({ recognizing: false });
    }
  },

  识别完成(text) {
    const 问题 = (text || '').trim();
    this.setData({ recognizing: false });
    if (!问题) {
      wx.showToast({ title: '没有识别到内容，请再说一次', icon: 'none' });
      return;
    }

    this.setData({ input: 问题 });
    if (this.data.sending) {
      wx.showToast({ title: '正在回答上一个问题，识别文字已填入输入框', icon: 'none' });
      return;
    }
    this.send(问题);
  },

  onInput(e) {
    this.setData({ input: e.detail.value });
  },

  onQuick(e) {
    const text = e.currentTarget.dataset.text;
    this.setData({ input: text });
    this.send(text);
  },

  onSend() {
    this.send(this.data.input);
  },

  send(raw) {
    const text = (raw || '').trim();
    if (!text || this.data.sending) return;

    const messages = this.data.messages.concat([{ role: 'me', text }]);
    this.setData({ messages, input: '', sending: true, scrollInto: 'qa-' + (messages.length - 1) });
    this.存会话(messages);

    api.askAi(text).then(res => {
      const d = res.data || res;
      const nextMessages = this.data.messages.concat([{
        role: 'ai',
        text: d.answer,
        dishes: (d.entities && d.entities.dishes) || []
      }]);
      this.setData({
        messages: nextMessages,
        sending: false,
        scrollInto: 'qa-' + (nextMessages.length - 1)
      });
      this.存会话(nextMessages);
    }).catch((err) => {
      const msg = (err && err.data && err.data.message) || '网络异常，稍后再试';
      const nextMessages = this.data.messages.concat([{ role: 'ai', text: msg, intent: '', source: '' }]);
      this.setData({
        messages: nextMessages,
        sending: false,
        scrollInto: 'qa-' + (nextMessages.length - 1)
      });
      this.存会话(nextMessages);
    });
  }
});
