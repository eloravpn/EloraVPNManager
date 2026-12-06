import Notification from '../toast';

const Http = {
  success(res) {
    Notification.success('Successful');
  },
  error(error) {
    if (error?.response) {
      const detail = error.response?.data?.detail;
      if (Array.isArray(detail)) {
        detail.forEach((i) => Notification.danger(`${i?.loc?.[1] || ''} ${i?.msg || ''}`.trim()));
      }
      switch (error.response.status) {
        case undefined:
          Notification.danger('Try Again');
          break;
        case 400:
          Notification.danger(detail || 'Bad Request');
          break;
        case 401:
          localStorage.clear();
          window.location.reload();
          break;
        case 403:
          Notification.danger('Access denied');
          break;
        case 404:
          Notification.danger(detail || 'Not Found');
          break;
        case 405:
          Notification.danger('درخواست مورد نطر قابل تغییر نمی باشد...!');
          break;
        case 409:
          Notification.danger(detail || 'Conflict');
          break;
        case 422:
          if (!Array.isArray(detail)) {
            Notification.danger(detail || 'Validation error');
          }
          break;
        case 500:
          Notification.danger('مشکل از سمت سرور می باشد لطفا با راهبر تماس بگیرید');
          break;
        default:
          break;
      }
    } else {
      Notification.danger('لطفا اینترنت را بررسی کنید و دوباره سعی کنید!');
    }
  }
};

export default Http;
