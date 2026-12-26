import { useState } from 'react';
import HttpService from 'components/httpService';
import api from 'components/httpService/api';
import Http from 'components/httpService/Http';

/** Saves a new link, or the one with this id. */
const useSaveLink = (id, onSaved) => {
  const [isSaving, setIsSaving] = useState(false);

  const save = (values) => {
    setIsSaving(true);
    const request = id
      ? HttpService().put(`${api.inboundLinks}/${id}`, values)
      : HttpService().post(api.inboundLinks, values);
    request
      .then((res) => {
        Http.success(res);
        onSaved(res.data);
      })
      // after a success it stays busy: a click while the dialog closes would save again
      .catch((err) => {
        Http.error(err);
        setIsSaving(false);
      });
  };

  return { save, isSaving };
};

export default useSaveLink;
