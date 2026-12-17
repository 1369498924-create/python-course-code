// 【模块职责】职责：批量取菜品 base64 小图的公共方法，解决真机对 http 图片域名校验导致整块空白的问题。
// 上游：营养首页（当季推荐）、私信聊天（菜品气泡）等页面调用。
// 下游：接口/接口请求.js 的 getDishThumbs，按 id 批量取图并返回映射。
// 菜品缩略图：真机对局域网 http 图片可能直接不加载，
// 改为让后端把 180px 小图压成 base64，随接口一起回到手机，绕开图片域名校验。
const api = require('../接口/接口请求.js');

const 缓存 = {};
const 缓存上限 = 240;

function 记缓存(id, data) {
  const keys = Object.keys(缓存);
  if (keys.length >= 缓存上限) {
    delete 缓存[keys[0]];
  }
  缓存[String(id)] = data;
}

// 只取当前页面需要的几道菜，避免一次把 878 张图塞进内存
function 取菜品缩略图(ids) {
  const 去重 = (ids || []).map(id => String(id || '')).filter(Boolean)
    .filter((id, index, list) => list.indexOf(id) === index);
  if (!去重.length) return Promise.resolve({});
  const 已有 = {};
  去重.forEach(id => { if (缓存[id]) 已有[id] = 缓存[id]; });
  const 缺失 = 去重.filter(id => !缓存[id]);
  if (!缺失.length) return Promise.resolve(已有);

  return api.getDishThumbs(缺失).then(res => {
    const data = (res && (res.data || res)) || {};
    Object.keys(data).forEach(id => {
      if (data[id]) {
        记缓存(id, data[id]);
        已有[id] = data[id];
      }
    });
    return 已有;
  }).catch(() => 已有);
}

module.exports = { 取菜品缩略图 };
