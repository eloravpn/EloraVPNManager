import dayjs from 'dayjs';
import timezone from 'dayjs/plugin/timezone';
import utc from 'dayjs/plugin/utc';
import html2canvas from 'html2canvas';
import { round, forEach } from 'lodash';
import Moment from 'moment-jalaali';

dayjs.extend(utc);
dayjs.extend(timezone);

const formValues = (obj, values) => {
  const newData = {};

  forEach(obj, function (value, key) {
    newData[key] = values[key];
  });
  return newData;
};

// The server stores naive UTC and sends no zone, so read it as UTC.
export const parseServerTime = (value) => {
  if (!value) return null;
  return dayjs(/(Z|[+-]\d\d:?\d\d)$/.test(value) ? value : `${value}Z`);
};

// Server times (they carry a "T") are shown in Tehran time, whatever zone the browser is in.
// Anything else was already converted by the caller.
const getDayPersian = (date, format = 'jYYYY/jM/jD HH:mm') => {
  if (!date) return 'No Date';
  if (date === 'Invalid Date') {
    return false;
  }
  Moment.loadPersian({ usePersianDigits: false });

  const local = /T/.test(date)
    ? parseServerTime(date).tz('Asia/Tehran').format('YYYY-MM-DD HH:mm')
    : date;
  return Moment(local, 'YYYY-MM-D HH:mm').format(format);
};

// Same answer for the table and the phone card.
export const timeLeft = ({ expired_at, started_at, modified_at }, now = dayjs()) => {
  if (!expired_at) return { label: 'No expiry', value: 0 };
  const end = parseServerTime(expired_at);
  if (!end.isAfter(now)) return { label: 'Expired', value: 100 };
  const days = Math.ceil(end.diff(now, 'day', true));
  const start = parseServerTime(started_at || modified_at);
  const total = start ? end.diff(start) : 0;
  const used = total > 0 ? (100 * dayjs(now).diff(start)) / total : 0;
  return {
    label: `${days} day${days === 1 ? '' : 's'}`,
    value: Math.min(100, Math.max(0, used))
  };
};

const dataForm = (data) => {
  var formData = new FormData();

  for (var i = 0; i < Object.keys(data).length; i++) {
    if (data[Object.keys(data)[i]] !== '' && data[Object.keys(data)[i]] !== null) {
      formData.append(Object.keys(data)[i], data[Object.keys(data)[i]]);
    }
  }

  return formData;
};

function stringToColor(string) {
  let hash = 0;
  let i;

  /* eslint-disable no-bitwise */
  for (i = 0; i < string.length; i += 1) {
    hash = string.charCodeAt(i) + ((hash << 5) - hash);
  }

  let color = '#';

  for (i = 0; i < 3; i += 1) {
    const value = (hash >> (i * 8)) & 0xff;
    color += `00${value.toString(16)}`.substr(-2);
  }
  /* eslint-enable no-bitwise */

  return color;
}

function stringAvatar(name) {
  return {
    sx: {
      bgcolor: stringToColor(name)
    },
    children: `${name?.split('')[0] ?? name?.split('')[0][0]}${
      name?.split('')[1] ?? name?.split('')[0]
    }`
  };
}

const getToday = () => {
  var date = new Date();

  var day = date.getDate();
  var month = date.getMonth() + 1;
  var year = date.getFullYear();

  if (month < 10) {
    month = `0${month}`;
  }

  if (day < 10) {
    day = `0${day}`;
  }

  return `${year}-${month}-${day}`;
};

const getExpireTime = (value) => {
  let numberOfMlSeconds = new Date().getTime();
  let addMlSeconds = 24 * value * 60 * 60 * 1000;
  let newDateObj = new Date(numberOfMlSeconds + addMlSeconds);

  // setexpiredAt(newDateObj.toString());
  return newDateObj.toISOString();
};

const getBetweenDate = (value) => {
  let numberOfMlSeconds = new Date().getTime();
  let addMlSeconds = 24 * value * 60 * 60 * 1000;
  let newDateObj = new Date(numberOfMlSeconds - addMlSeconds);

  // setexpiredAt(newDateObj.toString());
  return newDateObj.toISOString();
};

const convertToByte = (value) => {
  return value * Math.pow(1024, 3).toFixed(0);
};

const convertByteToInt = (value) => {
  return value / Math.pow(1024, 3);
};

const removeCharacter = (str, character, replace) => str.replace(character, replace);

const uuidGenerator = () => {
  return ([1e7] + -1e3 + -4e3 + -8e3 + -1e11).replace(/[018]/g, (c) =>
    (c ^ (crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> (c / 4)))).toString(16)
  );
};

const emailGenerator = () => {
  return Math.random().toString(36).slice(2, 8);
};

function largestElement(arr) {
  return arr.reduce((largest, current) => (+current > +largest ? +current : +largest), arr[0]);
}

// Pass unit '' for counts, or where the column header already names the currency.
const separateNum = (num, sep, unit = 'Toman') => {
  if (num) {
    var number = typeof num === 'number' ? num.toString() : num,
      separator = typeof sep === 'undefined' ? ',' : sep ? sep : ',';
    number = round(number);
    number = String(number).replace('.', '/');

    return (
      String(number).replace(/(\d)(?=(\d\d\d)+(?!\d))/g, '$1' + separator) +
      (unit ? ' ' + unit : '')
    );
  } else {
    return '0';
  }
};

const isPositive = (number) => {
  if (number > 0) return true;
  else return false;
};

export const exportAsImage = async (element, imageFileName) => {
  const html = document.getElementsByTagName('html')[0];
  const body = document.getElementsByTagName('body')[0];
  let htmlWidth = html.clientWidth;
  let bodyWidth = body.clientWidth;

  const newWidth = element.scrollWidth - element.clientWidth;

  if (newWidth > element.clientWidth) {
    htmlWidth += newWidth;
    bodyWidth += newWidth;
  }

  html.style.width = htmlWidth + 'px';
  body.style.width = bodyWidth + 'px';
  const canvas = await html2canvas(element, {
    scale: 2,
    allowTaint: false,
    imageTimeout: 5000,
    useCORS: true
  });
  const image = canvas.toDataURL('image/jpeg', 2.0);
  getDevice() ? shareImage(image, imageFileName) : downloadImage(image, imageFileName);
  html.style.width = null;
  body.style.width = null;
};

const getDevice = () => {
  const ua = navigator.userAgent;
  if (/(tablet|ipad|playbook|silk)|(android(?!.*mobi))/i.test(ua)) {
    return 'tablet';
  }
  if (
    /Mobile|iP(hone|od)|Android|BlackBerry|IEMobile|Kindle|Silk-Accelerated|(hpw|web)OS|Opera M(obi|ini)/.test(
      ua
    )
  ) {
    return true;
  }
  return false;
};

const shareImage = async (blobs, imageFileName) => {
  const blob = await (await fetch(blobs)).blob();

  const filesArray = [
    new File([blob], `${imageFileName}.jpeg`, {
      type: blob.type,
      lastModified: new Date().getTime()
    })
  ];
  const shareData = {
    files: filesArray
  };

  navigator
    .share(shareData)
    .then(() => {
      console.log('Shared successfully');
    })
    .catch((err) => console.log(err));
};

const downloadImage = (blob, fileName) => {
  const fakeLink = window.document.createElement('a');
  fakeLink.style = 'display:none;';
  fakeLink.download = fileName;

  fakeLink.href = blob;

  document.body.appendChild(fakeLink);
  fakeLink.click();
  document.body.removeChild(fakeLink);

  fakeLink.remove();
};

export {
  formValues,
  separateNum,
  uuidGenerator,
  getDayPersian,
  stringAvatar,
  dataForm,
  getExpireTime,
  convertToByte,
  convertByteToInt,
  getToday,
  removeCharacter,
  emailGenerator,
  largestElement,
  getBetweenDate,
  isPositive
};
