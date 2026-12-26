import Notification from '../toast';

const Http = {
  success(res) {
    Notification.success('Successful');
  },
  error(error) {
    if (error?.response) {
      const answer = error.response?.data?.detail;
      // some answers have a code for the screen next to the text
      const detail = answer?.message || answer;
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
          // the gate shows the password form for this one
          if (detail !== 'password_change_required') {
            Notification.danger(typeof detail === 'string' && detail ? detail : 'Access denied');
          }
          break;
        case 404:
          Notification.danger(detail || 'Not Found');
          break;
        case 405:
          Notification.danger('This cannot be changed');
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
          Notification.danger('Server error. Try again, or contact the administrator');
          break;
        default:
          Notification.danger(
            typeof detail === 'string' && detail ? detail : 'The request failed. Try again'
          );
          break;
      }
    } else {
      Notification.danger('No connection. Check your internet and try again');
    }
  }
};

export default Http;
